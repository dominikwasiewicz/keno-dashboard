import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import altair as alt
import requests
from bs4 import BeautifulSoup
import re
import datetime

st.set_page_config(
    page_title="Panel Analityczny Keno 1500 — Główna Dwójka 2/2 i Zakresy",
    layout="wide",
)

# =====================================================================
# STAŁE I FUNKCJE POMOCNICZE (CZAS, PRZERWA NOCNA 23:54 -> 06:30)
# =====================================================================
TEST_WINDOWS = [3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25]

# Dokładne prawdopodobieństwa losowe Keno (20 z 70)
PROB_2_2_T1 = (20 / 70) * (19 / 69) * 100.0                                  # ~7.87%
PROB_3_3_T1 = (20 / 70) * (19 / 69) * (18 / 68) * 100.0                      # ~2.08%
PROB_2PLUS_T1 = (
    (3 * 20 * 19 * 50 + 20 * 19 * 18) / (70 * 69 * 68)
) * 100.0                                                                    # ~19.44%
PROB_2_2_T2 = (1.0 - (1.0 - PROB_2_2_T1 / 100.0) ** 2) * 100.0               # ~15.12%
PROB_3_3_T2 = (1.0 - (1.0 - PROB_3_3_T1 / 100.0) ** 2) * 100.0               # ~4.12%
PROB_UNION_2_2_T2 = (
    1.0 - 2.0 * (50 / 70) ** 2 + ((50 / 70) * (49 / 69)) ** 2
) * 100.0                                                                    # ~23.69%

# Oczekiwana liczba pudeł (odstępów = 0 gdy trafienie po trafieniu) przy losowaniu niezależnym
EXP_MISS_2_2_T1 = (100.0 - PROB_2_2_T1) / PROB_2_2_T1                        # ~11.7
EXP_MISS_3_3_T1 = (100.0 - PROB_3_3_T1) / PROB_3_3_T1                        # ~47.0
EXP_MISS_2PLUS_T1 = (100.0 - PROB_2PLUS_T1) / PROB_2PLUS_T1                  # ~4.1
EXP_MISS_2_2_T2 = (100.0 - PROB_2_2_T2) / PROB_2_2_T2                        # ~5.6
EXP_MISS_3_3_T2 = (100.0 - PROB_3_3_T2) / PROB_3_3_T2                        # ~23.3

SESSION_START_MIN = 6 * 60 + 30   # 06:30
SESSION_END_MIN = 23 * 60 + 54    # 23:54


def parse_time_to_minutes(time_str: str):
    if not isinstance(time_str, str) or ":" not in time_str:
        return None
    try:
        parts = time_str.strip().split(":")
        h, m = int(parts[0]), int(parts[1])
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except Exception:
        return None
    return None


def get_next_draw_time_label(last_time_str: str) -> str:
    mins = parse_time_to_minutes(last_time_str)
    if mins is None:
        return "--:--"
    if mins >= SESSION_END_MIN:
        return "06:30 (następny dzień — przerwa 23:54➔06:30)"
    if mins < SESSION_START_MIN:
        return "06:30 (start sesji dziennej)"
    next_mins = mins + 4
    if next_mins > SESSION_END_MIN:
        return "06:30 (następny dzień — przerwa 23:54➔06:30)"
    return f"{next_mins // 60:02d}:{next_mins % 60:02d}"


def get_next_draw_time_short(last_time_str: str) -> str:
    mins = parse_time_to_minutes(last_time_str)
    if mins is None:
        return "--:--"
    if mins >= SESSION_END_MIN or mins < SESSION_START_MIN:
        return "06:30"
    next_mins = mins + 4
    if next_mins > SESSION_END_MIN:
        return "06:30"
    return f"{next_mins // 60:02d}:{next_mins % 60:02d}"


def assign_sessions_and_night_breaks(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy().reset_index(drop=True)
    mins_list = [parse_time_to_minutes(t) for t in df["draw_time"]]
    dates_list = df["draw_date"].tolist()

    session_ids = []
    night_break_before = []
    night_break_after = [False] * len(df)

    curr_session = 1
    for i in range(len(df)):
        if i == 0:
            session_ids.append(curr_session)
            night_break_before.append(False)
            continue

        m_prev = mins_list[i - 1]
        m_curr = mins_list[i]
        d_prev = dates_list[i - 1]
        d_curr = dates_list[i]

        is_break = False
        if m_prev is not None and m_curr is not None:
            if m_curr < m_prev or (m_curr - m_prev) > 60:
                is_break = True
        if d_prev and d_curr and d_prev != d_curr:
            is_break = True

        if is_break:
            curr_session += 1
            night_break_before.append(True)
            night_break_after[i - 1] = True
        else:
            night_break_before.append(False)

        session_ids.append(curr_session)

    df["draw_mins"] = mins_list
    df["session_id"] = session_ids
    df["night_break_before"] = night_break_before
    df["night_break_after"] = night_break_after
    return df


def z_score_prop(hits: int, trials: int, base_prob_pct: float):
    if trials <= 0:
        return 0.0
    p0 = base_prob_pct / 100.0
    p_hat = hits / trials
    se = np.sqrt(p0 * (1.0 - p0) / trials)
    return float((p_hat - p0) / se) if se > 0 else 0.0


def fmt_opt(val):
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return "-"
    return f"{val:.1f}" if isinstance(val, float) else str(val)


# =====================================================================
# POBIERANIE 1500 LOSOWAŃ KENO (Z UWZGLĘDNIENIEM DAT I GODZIN)
# =====================================================================
@st.cache_data(ttl=120)
def fetch_keno_full_history(target_draws: int = 1500):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    session = requests.Session()
    session.headers.update(headers)

    records_by_id = {}
    now = datetime.datetime.now()

    url_plan = [("https://wynikikeno.pl/", "")]
    for days_back in range(0, 11):
        target_date = now - datetime.timedelta(days=days_back)
        formatted_date = target_date.strftime("%d-%m-%Y")
        url_plan.append((f"https://wynikikeno.pl/losowanie/{formatted_date}", formatted_date))

    for url, page_date in url_plan:
        if len(records_by_id) >= target_draws + 40 and page_date != "":
            break
        try:
            resp = session.get(url, timeout=10)
            if resp.status_code != 200:
                continue
            resp.encoding = "utf-8"
            soup = BeautifulSoup(resp.text, "html.parser")

            full_text = soup.get_text(" ", strip=True)
            id_matches = list(re.finditer(r"#\s*(\d{6,8})", full_text))

            for idx_m, match in enumerate(id_matches):
                draw_id = match.group(1)
                if draw_id in records_by_id:
                    if not records_by_id[draw_id]["draw_date"] and page_date:
                        records_by_id[draw_id]["draw_date"] = page_date
                    continue

                prefix_start = max(0, match.start() - 40)
                prefix_text = full_text[prefix_start:match.start()]
                time_matches = re.findall(r"\b(\d{1,2}:\d{2})\b", prefix_text)
                draw_time = time_matches[-1] if time_matches else "--:--"
                if draw_time != "--:--" and len(draw_time) == 4:
                    draw_time = "0" + draw_time

                block_start = match.end()
                block_end = (
                    id_matches[idx_m + 1].start()
                    if (idx_m + 1 < len(id_matches))
                    else min(len(full_text), block_start + 450)
                )
                block_text = full_text[block_start:block_end]

                mnoznik_m = re.search(r"mnożnik\s*[x×✕\*]?\s*\d+", block_text, re.I)
                if mnoznik_m:
                    balls_text = block_text[mnoznik_m.end():]
                else:
                    balls_text = re.sub(r"\b[x×✕]\s*\d+\b", "", block_text, flags=re.I)

                balls_text = re.sub(r"\b\d{1,2}:\d{2}\b", "", balls_text)

                found_nums = re.findall(r"\b([0-9]{1,2})\b", balls_text)
                valid_nums = [int(n) for n in found_nums if 1 <= int(n) <= 70]

                unique_nums = []
                for n in valid_nums:
                    if n not in unique_nums:
                        unique_nums.append(n)
                    if len(unique_nums) == 20:
                        break

                if len(unique_nums) == 20:
                    keno_sorted = sorted(unique_nums)
                    rec = {
                        "draw_id": draw_id,
                        "draw_date": page_date,
                        "draw_time": draw_time,
                        "numbers_list": keno_sorted,
                        "numbers_set": set(keno_sorted),
                    }
                    for i in range(20):
                        rec[f"pos_{i+1}"] = keno_sorted[i]
                    records_by_id[draw_id] = rec

        except Exception:
            continue

    if records_by_id:
        df = pd.DataFrame(list(records_by_id.values()))
        df["nr_int"] = pd.to_numeric(df["draw_id"], errors="coerce")
        df = df.dropna(subset=["nr_int"]).sort_values(by="nr_int").reset_index(drop=True)

        if len(df) > target_draws:
            df = df.tail(target_draws).reset_index(drop=True)

        df = df.drop(columns=["nr_int"])
        df = assign_sessions_and_night_breaks(df)
        n_sessions = int(df["session_id"].nunique())
        return (
            df,
            f"🟢 Załadowano {len(df)} losowań ({n_sessions} sesji dziennych, przerwy 23:54➔06:30 wykryte)",
        )

    return pd.DataFrame(), "Nie udało się pobrać danych archiwalnych ze strony wynikikeno.pl."


# =====================================================================
# SILNIK ALGORYTMU (BEZ WYCIEKU + BEZ BIASU NISKICH LICZB + META)
# =====================================================================
def precompute_matrices(df: pd.DataFrame, respect_night_break: bool):
    n = len(df)
    pos_matrix = np.zeros((n, 20), dtype=np.int16)
    num_present = np.zeros((n, 71), dtype=np.int16)
    pos_hit_next = np.zeros((n, 20), dtype=np.int16)

    sessions = df["session_id"].to_numpy()
    sets_list = df["numbers_set"].tolist()
    lists_list = df["numbers_list"].tolist()

    for i in range(n):
        nums = lists_list[i]
        pos_matrix[i, :] = nums
        num_present[i, nums] = 1
        if i + 1 < n:
            if (not respect_night_break) or (sessions[i] == sessions[i + 1]):
                next_set = sets_list[i + 1]
                for p in range(20):
                    if nums[p] in next_set:
                        pos_hit_next[i, p] = 1

    prefix_num = np.vstack([np.zeros((1, 71), dtype=np.int32), np.cumsum(num_present, axis=0)])
    prefix_pos_hit = np.vstack([np.zeros((1, 20), dtype=np.int32), np.cumsum(pos_hit_next, axis=0)])

    return {
        "n": n,
        "pos_matrix": pos_matrix,
        "num_present": num_present,
        "pos_hit_next": pos_hit_next,
        "prefix_num": prefix_num,
        "prefix_pos_hit": prefix_pos_hit,
        "sessions": sessions,
        "sets_list": sets_list,
        "ids": df["draw_id"].tolist(),
        "dates": df["draw_date"].tolist(),
        "times": df["draw_time"].tolist(),
    }


def deterministic_tie_jitter(ball_values: np.ndarray, t: int) -> np.ndarray:
    """
    Deterministyczny, nieobciążony szum (<= 1e-4) używany wyłącznie przy dokładnych remisach,
    aby uniknąć faworyzowania najniższych liczb z lewej strony (pos_1..pos_20).
    """
    b_u = ball_values.astype(np.uint64)
    t_u = np.uint64(t + 1)
    h = (b_u * np.uint64(2654435761) ^ (t_u * np.uint64(2246822519))) & np.uint64(0xFFFFFFFF)
    h = ((h >> np.uint64(16)) ^ h) * np.uint64(0x45D9F3B) & np.uint64(0xFFFFFFFF)
    return (h.astype(np.float64) / 4294967296.0) * 1e-4


def predict_top5_at_step(
    t: int,
    window: int,
    strategy: str,
    data: dict,
    unbiased_tiebreak: bool = True,
):
    start = t - window + 1
    freq_70 = data["prefix_num"][t + 1] - data["prefix_num"][start]

    if strategy == "hot":
        in_t = data["num_present"][t]
        in_t_prev = data["num_present"][t - 1] if t >= 1 else np.zeros(71, dtype=np.int16)
        nums = np.arange(1, 71)
        scores = freq_70[1:71] * 100.0 + in_t[1:71] * 10.0 + in_t_prev[1:71] * 2.0
        if unbiased_tiebreak:
            scores = scores + deterministic_tie_jitter(nums, t)
        order = np.argsort(-scores, kind="mergesort")
        top5 = [int(nums[idx]) for idx in order[:5]]
        details = [
            {
                "ball": int(nums[idx]),
                "pos": None,
                "pos_hits": None,
                "freq": int(freq_70[nums[idx]]),
                "score": float(scores[idx]),
            }
            for idx in order[:5]
        ]
        return top5, details

    pos_hits = data["prefix_pos_hit"][t] - data["prefix_pos_hit"][start]
    balls_t = data["pos_matrix"][t]
    ball_freqs = freq_70[balls_t]
    last_trans_hit = data["pos_hit_next"][t - 1] if t >= 1 else np.zeros(20, dtype=np.int16)
    prev2_trans_hit = data["pos_hit_next"][t - 2] if t >= 2 else np.zeros(20, dtype=np.int16)

    if strategy == "pure_pos":
        scores = pos_hits.astype(np.float64)
    else:
        scores = (
            pos_hits.astype(np.float64) * 100.0
            + ball_freqs.astype(np.float64) * 10.0
            + last_trans_hit.astype(np.float64) * 3.0
            + prev2_trans_hit.astype(np.float64) * 1.0
        )

    if unbiased_tiebreak:
        scores = scores + deterministic_tie_jitter(balls_t, t)

    order = np.argsort(-scores, kind="mergesort")
    top5 = [int(balls_t[p]) for p in order[:5]]
    details = [
        {
            "ball": int(balls_t[p]),
            "pos": int(p + 1),
            "pos_hits": int(pos_hits[p]),
            "freq": int(ball_freqs[p]),
            "score": float(scores[p]),
        }
        for p in order[:5]
    ]
    return top5, details


def compute_gap_stats(hit_trial_indices: list, total_trials: int) -> dict:
    """
    Ujednolicona definicja odstępu: liczba kolejnych pudeł (losowań bez trafienia).
    Dwa trafienia pod rząd dają odstęp = 0 (zgodne z kolumną Odst.2 / Odst.3 w tabeli).
    """
    if total_trials <= 0:
        return {
            "hits": 0,
            "current_gap": 0,
            "avg_gap": None,
            "median_gap": None,
            "min_gap": None,
            "max_gap": 0,
            "last_gaps": [],
        }

    if not hit_trial_indices:
        return {
            "hits": 0,
            "current_gap": total_trials,
            "avg_gap": None,
            "median_gap": None,
            "min_gap": None,
            "max_gap": total_trials,
            "last_gaps": [],
        }

    gaps_between = [
        hit_trial_indices[i] - hit_trial_indices[i - 1] - 1
        for i in range(1, len(hit_trial_indices))
    ]
    leading_gap = int(hit_trial_indices[0])
    current_gap = int((total_trials - 1) - hit_trial_indices[-1])

    if gaps_between:
        avg_gap = float(np.mean(gaps_between))
        median_gap = float(np.median(gaps_between))
        min_gap = int(np.min(gaps_between))
        max_gap = int(max(int(np.max(gaps_between)), leading_gap, current_gap))
    else:
        avg_gap = None
        median_gap = None
        min_gap = None
        max_gap = int(max(leading_gap, current_gap))

    return {
        "hits": len(hit_trial_indices),
        "current_gap": current_gap,
        "avg_gap": avg_gap,
        "median_gap": median_gap,
        "min_gap": min_gap,
        "max_gap": max_gap,
        "last_gaps": gaps_between[-10:],
    }


def build_summary_row(label: str, w_info: dict, is_meta: bool = False) -> dict:
    g2_t1 = w_info["gap_2_2_t1"]
    g3_t1 = w_info["gap_3_3_t1"]
    g2_t2 = w_info["gap_2_2_t2"]
    next_top5 = w_info["next_top5"]

    return {
        "Zakres": label,
        "Próby T+1": w_info["trials_t1"],
        "Traf. 2/2 (T+1)": g2_t1["hits"],
        "% 2/2 (T+1)": round(w_info["pct_2_2_t1"], 2),
        "z 2/2 (T+1)": round(z_score_prop(g2_t1["hits"], w_info["trials_t1"], PROB_2_2_T1), 2),
        "Traf. 3/3 (T+1)": g3_t1["hits"],
        "% 3/3 (T+1)": round(w_info["pct_3_3_t1"], 2),
        "Akt. odst. 2/2": g2_t1["current_gap"],
        "Śr. odst. 2/2": round(g2_t1["avg_gap"], 1) if g2_t1["avg_gap"] is not None else np.nan,
        "Max odst. 2/2": g2_t1["max_gap"],
        "Akt. odst. 3/3": g3_t1["current_gap"],
        "Próby 2-los.": w_info["trials_t2"],
        "Traf. 2/2 (2-los.)": g2_t2["hits"],
        "% 2/2 (T+1/T+2)": round(w_info["pct_2_2_t2"], 2),
        "Traf. 3/3 (2-los.)": w_info["gap_3_3_t2"]["hits"],
        "% 3/3 (T+1/T+2)": round(w_info["pct_3_3_t2"], 2),
        "% 2/2 (suma T+1∪T+2)": round(w_info["pct_union_t2"], 2),
        "Akt. odst. 2/2 (2-los.)": g2_t2["current_gap"],
        "Score T+1": round(w_info["score_t1"], 2),
        "Score 2-los.": round(w_info["score_t2"], 2),
        "Dwójka #1+#2": f"{next_top5[0]:02d}, {next_top5[1]:02d}",
        "#3": f"{next_top5[2]:02d}",
        "#4|5": f"{next_top5[3]:02d}|{next_top5[4]:02d}",
        "_is_meta": is_meta,
    }


def compute_meta_walkforward(
    data: dict,
    windows: list,
    detailed_by_window: dict,
    meta_lookback: int,
    use_t2: bool,
    optimize_goal: str,
    strategy: str,
    respect_night_break: bool,
    strict_session_window: bool,
    unbiased_tiebreak: bool,
):
    """
    Uczciwy test out-of-sample (walk-forward) meta-selektora:
    na kroku t wybiera okno W wyłącznie na podstawie ostatnich `meta_lookback`
    zakończonych prób (s <= t-1 dla T+1, s <= t-2 dla T+2).
    """
    n = data["n"]
    sessions = data["sessions"]
    avail_w = [w for w in windows if w in detailed_by_window]
    if not avail_w:
        return None

    num_w = len(avail_w)
    valid_t1_mat = np.zeros((num_w, n), dtype=np.int8)
    valid_t2_mat = np.zeros((num_w, n), dtype=np.int8)
    hit22_t1_mat = np.zeros((num_w, n), dtype=np.int8)
    hit33_t1_mat = np.zeros((num_w, n), dtype=np.int8)
    hit22_t2_mat = np.zeros((num_w, n), dtype=np.int8)
    hit33_t2_mat = np.zeros((num_w, n), dtype=np.int8)
    entry_lookup = [{} for _ in range(num_w)]

    for wi, w in enumerate(avail_w):
        for entry in detailed_by_window[w]["all_trials_log"]:
            s = entry["src_idx"]
            entry_lookup[wi][s] = entry
            valid_t1_mat[wi, s] = 1
            hit22_t1_mat[wi, s] = int(entry["hit_2_2_t1"])
            hit33_t1_mat[wi, s] = int(entry["hit_3_3_t1"])
            if entry["has_t2"]:
                valid_t2_mat[wi, s] = 1
                hit22_t2_mat[wi, s] = int(entry["hit_2_2_t2"])
                hit33_t2_mat[wi, s] = int(entry["hit_3_3_t2"])

    v_mat = valid_t2_mat if use_t2 else valid_t1_mat
    h22_mat = hit22_t2_mat if use_t2 else hit22_t1_mat
    h33_mat = hit33_t2_mat if use_t2 else hit33_t1_mat
    min_req = max(15, min(40, meta_lookback // 2))

    def score_window(p22: float, p33: float):
        if optimize_goal.startswith("Złożone"):
            return (p22 + 3.5 * p33, p22)
        elif optimize_goal.startswith("Maksymalna trafialność 2/2"):
            return (p22, p33)
        else:
            return (p33, p22)

    meta_log = []
    trials_t1 = 0
    trials_t2 = 0
    hits_2_2_t1_idx = []
    hits_3_3_t1_idx = []
    hits_2plus_t1_idx = []
    hits_2_2_t2_idx = []
    hits_3_3_t2_idx = []
    hits_2plus_t2_idx = []
    hits_2_2_union_t2 = 0

    for t in range(n - 1):
        cutoff = (t - 1) if use_t2 else t
        if cutoff < min_req:
            continue

        best_key = None
        best_wi = None
        for wi, w in enumerate(avail_w):
            if v_mat[wi, t] == 0:
                continue
            past_idx = np.flatnonzero(v_mat[wi, :cutoff])
            if len(past_idx) < min_req:
                continue
            past_sel = past_idx[-meta_lookback:]
            p22 = float(h22_mat[wi, past_sel].mean() * 100.0)
            p33 = float(h33_mat[wi, past_sel].mean() * 100.0)
            sc1, sc2 = score_window(p22, p33)
            # Przy dokładnym remisie preferujemy okna bliższe środkowi (bez faworyzowania Z3)
            key = (sc1, sc2, -abs(w - 10))
            if best_key is None or key > best_key:
                best_key = key
                best_wi = wi

        if best_wi is None:
            continue

        chosen_w = avail_w[best_wi]
        base_entry = entry_lookup[best_wi][t]
        cloned = dict(base_entry)
        cloned["trial_idx"] = trials_t1
        cloned["chosen_w"] = chosen_w

        if cloned["hit_2_2_t1"]:
            hits_2_2_t1_idx.append(trials_t1)
        if cloned["hit_3_3_t1"]:
            hits_3_3_t1_idx.append(trials_t1)
        if cloned["hit_2plus_t1"]:
            hits_2plus_t1_idx.append(trials_t1)

        if cloned["has_t2"]:
            if cloned["hit_2_2_t2"]:
                hits_2_2_t2_idx.append(trials_t2)
            if cloned["hit_3_3_t2"]:
                hits_3_3_t2_idx.append(trials_t2)
            if cloned["hit_2plus_t2"]:
                hits_2plus_t2_idx.append(trials_t2)
            if cloned["union_2_2_t2"]:
                hits_2_2_union_t2 += 1
            trials_t2 += 1

        meta_log.append(cloned)
        trials_t1 += 1

    # Wybór okna na KOLEJNE (nadchodzące) losowanie t = n - 1
    next_cutoff = (n - 2) if use_t2 else (n - 1)
    best_next_key = None
    meta_next_w = avail_w[0]
    for wi, w in enumerate(avail_w):
        if respect_night_break and strict_session_window:
            if (n - w) < 0 or sessions[n - w] != sessions[n - 1]:
                continue
        past_idx = np.flatnonzero(v_mat[wi, :next_cutoff])
        if len(past_idx) < min_req:
            continue
        past_sel = past_idx[-meta_lookback:]
        p22 = float(h22_mat[wi, past_sel].mean() * 100.0)
        p33 = float(h33_mat[wi, past_sel].mean() * 100.0)
        sc1, sc2 = score_window(p22, p33)
        key = (sc1, sc2, -abs(w - 10))
        if best_next_key is None or key > best_next_key:
            best_next_key = key
            meta_next_w = w

    next_top5, next_details = predict_top5_at_step(
        n - 1, meta_next_w, strategy, data, unbiased_tiebreak=unbiased_tiebreak
    )

    pct_2_2_t1 = (len(hits_2_2_t1_idx) / trials_t1 * 100.0) if trials_t1 > 0 else 0.0
    pct_3_3_t1 = (len(hits_3_3_t1_idx) / trials_t1 * 100.0) if trials_t1 > 0 else 0.0
    pct_2_2_t2 = (len(hits_2_2_t2_idx) / trials_t2 * 100.0) if trials_t2 > 0 else 0.0
    pct_3_3_t2 = (len(hits_3_3_t2_idx) / trials_t2 * 100.0) if trials_t2 > 0 else 0.0
    pct_union_t2 = (hits_2_2_union_t2 / trials_t2 * 100.0) if trials_t2 > 0 else 0.0

    return {
        "window": "META",
        "is_meta": True,
        "meta_lookback": meta_lookback,
        "next_chosen_w": meta_next_w,
        "trials_t1": trials_t1,
        "trials_t2": trials_t2,
        "pct_2_2_t1": pct_2_2_t1,
        "pct_3_3_t1": pct_3_3_t1,
        "pct_2_2_t2": pct_2_2_t2,
        "pct_3_3_t2": pct_3_3_t2,
        "pct_union_t2": pct_union_t2,
        "gap_2_2_t1": compute_gap_stats(hits_2_2_t1_idx, trials_t1),
        "gap_3_3_t1": compute_gap_stats(hits_3_3_t1_idx, trials_t1),
        "gap_2plus_t1": compute_gap_stats(hits_2plus_t1_idx, trials_t1),
        "gap_2_2_t2": compute_gap_stats(hits_2_2_t2_idx, trials_t2),
        "gap_3_3_t2": compute_gap_stats(hits_3_3_t2_idx, trials_t2),
        "gap_2plus_t2": compute_gap_stats(hits_2plus_t2_idx, trials_t2),
        "next_top5": next_top5,
        "next_details": next_details,
        "all_trials_log": meta_log,
        "score_t1": pct_2_2_t1 + 3.5 * pct_3_3_t1,
        "score_t2": pct_2_2_t2 + 3.5 * pct_3_3_t2,
    }


def run_backtest_all_windows(
    df: pd.DataFrame,
    windows: list,
    strategy: str,
    respect_night_break: bool,
    strict_session_window: bool,
    unbiased_tiebreak: bool,
    meta_lookback: int,
    use_t2: bool,
    optimize_goal: str,
):
    data = precompute_matrices(df, respect_night_break=respect_night_break)
    n = data["n"]
    sessions = data["sessions"]
    sets_list = data["sets_list"]

    summary_rows = []
    detailed_by_window = {}

    for w in windows:
        if n < w + 2:
            continue

        trials_t1 = 0
        trials_t2 = 0

        hits_2_2_t1_idx = []
        hits_3_3_t1_idx = []
        hits_2plus_t1_idx = []
        hits_2_2_t2_idx = []
        hits_3_3_t2_idx = []
        hits_2plus_t2_idx = []
        hits_2_2_union_t2 = 0

        all_trials_log = []

        for t in range(w - 1, n - 1):
            if respect_night_break and strict_session_window:
                if sessions[t - w + 1] != sessions[t]:
                    continue

            valid_t1 = (not respect_night_break) or (sessions[t] == sessions[t + 1])
            if not valid_t1:
                continue

            top5, _ = predict_top5_at_step(
                t, w, strategy, data, unbiased_tiebreak=unbiased_tiebreak
            )
            p1, p2, p3, p4, p5 = top5

            # --- WERYFIKACJA T+1 ---
            set1 = sets_list[t + 1]
            h1_t1, h2_t1, h3_t1 = (p1 in set1), (p2 in set1), (p3 in set1)
            h4_t1, h5_t1 = (p4 in set1), (p5 in set1)

            c2_t1 = int(h1_t1) + int(h2_t1)
            c3_t1 = c2_t1 + int(h3_t1)
            hit_2_2_t1 = (c2_t1 == 2)
            hit_3_3_t1 = (c3_t1 == 3)
            hit_2plus_t1 = (c3_t1 >= 2)

            if hit_2_2_t1:
                hits_2_2_t1_idx.append(trials_t1)
            if hit_3_3_t1:
                hits_3_3_t1_idx.append(trials_t1)
            if hit_2plus_t1:
                hits_2plus_t1_idx.append(trials_t1)

            # --- WERYFIKACJA T+1 lub T+2 ---
            has_t2 = (t + 2 < n) and ((not respect_night_break) or (sessions[t] == sessions[t + 2]))
            hit_2_2_t2 = False
            hit_3_3_t2 = False
            hit_2plus_t2 = False
            union_2_2_t2 = False
            t2_winner = None
            t2_hits_flags = (h1_t1, h2_t1, h3_t1, h4_t1, h5_t1)
            t2_c2 = c2_t1
            t2_c3 = c3_t1

            if has_t2:
                set2 = sets_list[t + 2]
                h1_s2, h2_s2, h3_s2 = (p1 in set2), (p2 in set2), (p3 in set2)
                h4_s2, h5_s2 = (p4 in set2), (p5 in set2)

                c2_s2 = int(h1_s2) + int(h2_s2)
                c3_s2 = c2_s2 + int(h3_s2)

                hit_2_2_t2 = hit_2_2_t1 or (c2_s2 == 2)
                hit_3_3_t2 = hit_3_3_t1 or (c3_s2 == 3)
                hit_2plus_t2 = hit_2plus_t1 or (c3_s2 >= 2)

                rank_s1 = (int(hit_3_3_t1), int(hit_2_2_t1), c3_t1, c2_t1)
                rank_s2 = (int(c3_s2 == 3), int(c2_s2 == 2), c3_s2, c2_s2)
                if rank_s2 > rank_s1:
                    t2_winner = "T+2"
                    t2_hits_flags = (h1_s2, h2_s2, h3_s2, h4_s2, h5_s2)
                    t2_c2 = c2_s2
                    t2_c3 = c3_s2
                else:
                    t2_winner = "T+1"

                union_12 = set1 | set2
                union_2_2_t2 = (p1 in union_12) and (p2 in union_12)
                if union_2_2_t2:
                    hits_2_2_union_t2 += 1

                if hit_2_2_t2:
                    hits_2_2_t2_idx.append(trials_t2)
                if hit_3_3_t2:
                    hits_3_3_t2_idx.append(trials_t2)
                if hit_2plus_t2:
                    hits_2plus_t2_idx.append(trials_t2)

                trials_t2 += 1

            all_trials_log.append({
                "src_idx": t,
                "trial_idx": trials_t1,
                "session_id": int(sessions[t + 1]),
                "target_id": data["ids"][t + 1],
                "target_date": data["dates"][t + 1],
                "target_time": data["times"][t + 1],
                "src_id": data["ids"][t],
                "src_time": data["times"][t],
                "chosen_w": w,
                "top5": top5,
                "flags_t1": (h1_t1, h2_t1, h3_t1, h4_t1, h5_t1),
                "c2_t1": c2_t1,
                "c3_t1": c3_t1,
                "hit_2_2_t1": hit_2_2_t1,
                "hit_3_3_t1": hit_3_3_t1,
                "hit_2plus_t1": hit_2plus_t1,
                "has_t2": has_t2,
                "t2_winner": t2_winner,
                "flags_t2": t2_hits_flags,
                "c2_t2": t2_c2,
                "c3_t2": t2_c3,
                "hit_2_2_t2": hit_2_2_t2,
                "hit_3_3_t2": hit_3_3_t2,
                "hit_2plus_t2": hit_2plus_t2,
                "union_2_2_t2": union_2_2_t2,
            })

            trials_t1 += 1

        next_top5, next_details = predict_top5_at_step(
            n - 1, w, strategy, data, unbiased_tiebreak=unbiased_tiebreak
        )

        pct_2_2_t1 = (len(hits_2_2_t1_idx) / trials_t1 * 100.0) if trials_t1 > 0 else 0.0
        pct_3_3_t1 = (len(hits_3_3_t1_idx) / trials_t1 * 100.0) if trials_t1 > 0 else 0.0
        pct_2_2_t2 = (len(hits_2_2_t2_idx) / trials_t2 * 100.0) if trials_t2 > 0 else 0.0
        pct_3_3_t2 = (len(hits_3_3_t2_idx) / trials_t2 * 100.0) if trials_t2 > 0 else 0.0
        pct_union_t2 = (hits_2_2_union_t2 / trials_t2 * 100.0) if trials_t2 > 0 else 0.0

        w_info = {
            "window": w,
            "is_meta": False,
            "trials_t1": trials_t1,
            "trials_t2": trials_t2,
            "pct_2_2_t1": pct_2_2_t1,
            "pct_3_3_t1": pct_3_3_t1,
            "pct_2_2_t2": pct_2_2_t2,
            "pct_3_3_t2": pct_3_3_t2,
            "pct_union_t2": pct_union_t2,
            "gap_2_2_t1": compute_gap_stats(hits_2_2_t1_idx, trials_t1),
            "gap_3_3_t1": compute_gap_stats(hits_3_3_t1_idx, trials_t1),
            "gap_2plus_t1": compute_gap_stats(hits_2plus_t1_idx, trials_t1),
            "gap_2_2_t2": compute_gap_stats(hits_2_2_t2_idx, trials_t2),
            "gap_3_3_t2": compute_gap_stats(hits_3_3_t2_idx, trials_t2),
            "gap_2plus_t2": compute_gap_stats(hits_2plus_t2_idx, trials_t2),
            "next_top5": next_top5,
            "next_details": next_details,
            "all_trials_log": all_trials_log,
            "score_t1": pct_2_2_t1 + 3.5 * pct_3_3_t1,
            "score_t2": pct_2_2_t2 + 3.5 * pct_3_3_t2,
        }
        detailed_by_window[w] = w_info
        summary_rows.append(build_summary_row(f"Z{w}", w_info, is_meta=False))

    # Dodatkowy test out-of-sample dynamicznego wyboru najlepszego okna (META)
    meta_info = compute_meta_walkforward(
        data=data,
        windows=windows,
        detailed_by_window=detailed_by_window,
        meta_lookback=meta_lookback,
        use_t2=use_t2,
        optimize_goal=optimize_goal,
        strategy=strategy,
        respect_night_break=respect_night_break,
        strict_session_window=strict_session_window,
        unbiased_tiebreak=unbiased_tiebreak,
    )

    df_summary = pd.DataFrame(summary_rows)
    return df_summary, detailed_by_window, meta_info


# =====================================================================
# KOMPONENT WIZUALNY: MAPA KAFELKÓW + MOBILNA TABELA GŁÓWNEJ DWÓJKI 2/2
# =====================================================================
def render_heatmap_and_mobile_table(
    w_data: dict,
    use_t2: bool,
    track_mode: str,
    threshold_2: int,
    threshold_3: int,
    n_games: int,
    next_draw_id: int,
    next_time_short: str,
    strategy_short: str,
):
    raw_log = w_data["all_trials_log"]
    filtered_log = [r for r in raw_log if r["has_t2"]] if use_t2 else raw_log

    if not filtered_log:
        st.info("Brak wystarczającej liczby gier do wyświetlenia mapy i tabeli.")
        return

    slice_log = filtered_log[-n_games:] if len(filtered_log) > n_games else filtered_log
    total_n = len(slice_log)
    is_meta = bool(w_data.get("is_meta", False))
    w_label = (
        f"META (okno {w_data['meta_lookback']}g)"
        if is_meta
        else f"Z{w_data['window']}"
    )

    is_pair_mode = (track_mode == "pair")
    active_thresh = threshold_2 if is_pair_mode else threshold_3
    odst_header = "Odst.2" if is_pair_mode else "Odst.3"
    yellow_legend_lbl = (
        f"Odst. 2/2 &gt;{threshold_2}"
        if is_pair_mode
        else f"Odst. 2+/3 &gt;{threshold_3}"
    )

    # Przebieg chronologiczny po wycinku slice_log (odstęp = liczba pudeł od trafienia)
    gap_22 = 0
    max_gap_22 = 0
    cnt_22 = 0
    cnt_min12 = 0

    gap_2plus = 0
    max_gap_2plus = 0
    cnt_2plus = 0
    cnt_33 = 0

    enriched_rows = []
    for item in slice_log:
        if use_t2:
            flags = item["flags_t2"]
            c2 = item["c2_t2"]
            c3 = item["c3_t2"]
            is_33 = item["hit_3_3_t2"]
            is_22 = item["hit_2_2_t2"]
            is_2plus = item["hit_2plus_t2"]
            tag_sub = item["t2_winner"] or "T+1"
        else:
            flags = item["flags_t1"]
            c2 = item["c2_t1"]
            c3 = item["c3_t1"]
            is_33 = item["hit_3_3_t1"]
            is_22 = item["hit_2_2_t1"]
            is_2plus = item["hit_2plus_t1"]
            tag_sub = ""

        # Liczenie odstępu dla GŁÓWNEJ DWÓJKI (#1+#2): reset TYLKO przy trafieniu 2/2 (lub 3/3)!
        if c2 >= 1:
            cnt_min12 += 1
        if is_22:
            cnt_22 += 1
            gap_22 = 0
        else:
            gap_22 += 1
            if gap_22 > max_gap_22:
                max_gap_22 = gap_22

        # Liczenie odstępu dla 2+/3 (tryb pomocniczy)
        if is_2plus:
            cnt_2plus += 1
            gap_2plus = 0
        else:
            gap_2plus += 1
            if gap_2plus > max_gap_2plus:
                max_gap_2plus = gap_2plus

        if is_33:
            cnt_33 += 1

        active_gap = gap_22 if is_pair_mode else gap_2plus
        active_hit = is_22 if is_pair_mode else is_2plus
        is_warn = (not active_hit) and (active_gap > active_thresh)

        enriched_rows.append({
            **item,
            "flags": flags,
            "c2": c2,
            "c3": c3,
            "is_33": is_33,
            "is_22": is_22,
            "is_2plus": is_2plus,
            "gap_22": gap_22,
            "gap_2plus": gap_2plus,
            "active_gap": active_gap,
            "active_hit": active_hit,
            "is_warn": is_warn,
            "tag_sub": tag_sub,
        })

    pct_22 = (cnt_22 / total_n * 100.0) if total_n > 0 else 0.0
    pct_2plus = (cnt_2plus / total_n * 100.0) if total_n > 0 else 0.0
    akt_22 = enriched_rows[-1]["gap_22"]
    akt_2plus = enriched_rows[-1]["gap_2plus"]
    akt_active = akt_22 if is_pair_mode else akt_2plus
    akt_is_yellow = akt_active > active_thresh

    horizon_tag = "2-los." if use_t2 else "T+1"

    # --- KAFELKI MAPY (CHRONOLOGICZNIE OD LEWEJ DO PRAWEJ) ---
    cols_per_row = 30
    tiles_html = []
    for r in enriched_rows:
        p1, p2, p3, _, _ = r["top5"]
        if r["is_33"]:
            t_cls = "t-cyan"
            res_lbl = "3/3★"
        elif r["is_22"]:
            t_cls = "t-red"
            res_lbl = "2/2 (Dwójka)"
        elif r["is_warn"]:
            # Żółty alert przekroczenia progu ma priorytet nad pobocznym 2/3!
            t_cls = "t-yellow"
            res_lbl = f"{r['c3']}/3 ({r['c2']}/2)"
        elif r["is_2plus"]:
            t_cls = "t-green"
            res_lbl = f"2/3 ({r['c2']}/2)"
        else:
            t_cls = "t-miss"
            res_lbl = f"{r['c3']}/3 ({r['c2']}/2)"

        tip = (
            f"Los. #{r['target_id']} ({r['target_time']}) | "
            f"Dwójka: {p1:02d}-{p2:02d} | #3: {p3:02d} | Wyn: {res_lbl} | "
            f"{odst_header}: {'TRAF' if r['active_hit'] else r['active_gap']}"
        )
        tiles_html.append(f"<div class='tile {t_cls}' title='{tip}'></div>")

    # --- WIERSZE TABELI (OD NAJNOWSZEGO DO NAJSTARSZEGO) ---
    next_top5 = w_data["next_top5"]
    next_odst_html = (
        f"<div class='odst-next'>NOWY</div><div class='odst-next-warn'>&#9888;akt:{akt_active}</div>"
        if akt_is_yellow
        else f"<div class='odst-next'>NOWY</div><div class='odst-next-sub'>akt:{akt_active}</div>"
    )
    next_meta_tag = (
        f"<span class='meta-chip'>Z{w_data['next_chosen_w']}</span>" if is_meta else ""
    )

    rows_html = [
        f"<tr class='row-next'>"
        f"<td class='col-los'><div class='los-id' style='color:#7dd3fc;'>&#9654; {next_draw_id}</div>"
        f"<div class='los-tm'>{next_time_short} {next_meta_tag}</div></td>"
        f"<td class='col-tri'><div class='tri-wrap'>"
        f"<span class='pair-group'>"
        f"<span class='pill pill-next-pair'>{next_top5[0]:02d}</span>"
        f"<span class='pill pill-next-pair'>{next_top5[1]:02d}</span>"
        f"</span>"
        f"<span class='pill pill-next-3'>{next_top5[2]:02d}</span>"
        f"</div></td>"
        f"<td class='col-wyn'><span class='badge b-next'>TYP</span></td>"
        f"<td class='col-odst'>{next_odst_html}</td>"
        f"<td class='col-45'><span class='n45-next'>{next_top5[3]:02d}</span>"
        f"<span class='sep'>|</span><span class='n45-next'>{next_top5[4]:02d}</span></td>"
        f"</tr>"
    ]

    for idx in range(total_n - 1, -1, -1):
        r = enriched_rows[idx]
        p1, p2, p3, p4, p5 = r["top5"]
        h1, h2, h3, h4, h5 = r["flags"]

        # Kolor wiersza + etykieta wyniku (priorytet: 3/3★ -> 2/2 Dwójka -> Żółty alert >próg -> 2/3 poboczne)
        if r["is_33"]:
            row_cls = "row-cyan"
            wyn_html = "<span class='badge b-cyan'>3/3&#9733;</span>"
        elif r["is_22"]:
            row_cls = "row-red"
            wyn_html = "<span class='badge b-red'>2/2</span>"
        elif r["is_warn"]:
            row_cls = "row-yellow"
            if r["is_2plus"]:
                wyn_html = f"<span class='badge b-green-dim'>2/3</span><div class='sub-pair'>{r['c2']}/2</div>"
            elif r["c2"] == 1:
                wyn_html = "<span class='wyn-part'>1/2</span>"
            else:
                wyn_html = f"<span class='wyn-yellow'>{r['c3']}/3</span>"
        elif r["is_2plus"]:
            row_cls = "row-green"
            wyn_html = f"<span class='badge b-green'>2/3</span><div class='sub-pair'>{r['c2']}/2</div>"
        elif r["c2"] == 1:
            row_cls = "row-norm"
            wyn_html = "<span class='wyn-part'>1/2</span>"
        else:
            row_cls = "row-norm"
            wyn_html = f"<span class='wyn-dim'>{r['c3']}/3</span>"

        if use_t2 and r["active_hit"] and r["tag_sub"]:
            wyn_html += f"<div class='sub-t2'>{r['tag_sub']}</div>"

        # Pigułki: pełne trafienie głównej dwójki vs pojedyncze trafienie w parze vs #3
        if r["is_22"]:
            cls_p1 = "pill-hit-pair-full"
            cls_p2 = "pill-hit-pair-full"
        else:
            cls_p1 = "pill-hit-pair-part" if h1 else "pill-miss"
            cls_p2 = "pill-hit-pair-part" if h2 else "pill-miss"
        cls_p3 = "pill-hit-3" if h3 else "pill-miss"

        # Kolumna Odst.2 / Odst.3
        if r["active_hit"]:
            odst_html = "<span class='odst-traf'>TRAF</span>"
        elif r["is_warn"]:
            odst_html = f"<span class='odst-yellow'>&#9888;{r['active_gap']}</span>"
        else:
            odst_html = f"<span class='odst-num'>{r['active_gap']}</span>"

        c4_cls = "n45-hit" if h4 else "n45-dim"
        c5_cls = "n45-hit" if h5 else "n45-dim"
        meta_chip = f" <span class='meta-chip'>Z{r['chosen_w']}</span>" if is_meta else ""

        rows_html.append(
            f"<tr class='{row_cls}'>"
            f"<td class='col-los'><div class='los-id'>{r['target_id']}</div>"
            f"<div class='los-tm'>{r['target_time']}{meta_chip}</div></td>"
            f"<td class='col-tri'><div class='tri-wrap'>"
            f"<span class='pair-group'>"
            f"<span class='pill {cls_p1}'>{p1:02d}</span>"
            f"<span class='pill {cls_p2}'>{p2:02d}</span>"
            f"</span>"
            f"<span class='pill {cls_p3}'>{p3:02d}</span>"
            f"</div></td>"
            f"<td class='col-wyn'>{wyn_html}</td>"
            f"<td class='col-odst'>{odst_html}</td>"
            f"<td class='col-45'><span class='{c4_cls}'>{p4:02d}</span>"
            f"<span class='sep'>|</span><span class='{c5_cls}'>{p5:02d}</span></td>"
            f"</tr>"
        )

        if idx > 0 and enriched_rows[idx - 1]["session_id"] != r["session_id"]:
            prev_tm = enriched_rows[idx - 1]["target_time"]
            rows_html.append(
                f"<tr class='row-night'>"
                f"<td colspan='5'>&#127769; PRZERWA NOCNA ({prev_tm} &#10140; {r['target_time']})</td>"
                f"</tr>"
            )

    summary_html = (
        f"Ost. <b>{total_n}</b> gier ({w_label} {strategy_short}, {horizon_tag}) &bull; "
        f"Główna dwójka <span class='code-tag'>#1+#2</span>: "
        f"<b class='hl-red'>2/2: {cnt_22}/{total_n} ({pct_22:.1f}%)</b>, "
        f"min.1/2: <b>{cnt_min12}/{total_n}</b>, "
        f"odst. 2/2: <b class='{'hl-yellow' if akt_22 > threshold_2 else ''}'>akt. {akt_22}g</b> / max <b>{max_gap_22}g</b> "
        f"&nbsp;|&nbsp; Trójka: <b class='hl-cyan'>3/3: {cnt_33}x</b>, "
        f"2+/3: <b>{cnt_2plus}/{total_n} ({pct_2plus:.1f}%)</b>, "
        f"odst. 2+/3: akt. <b>{akt_2plus}g</b> / max <b>{max_gap_2plus}g</b>"
    )

    full_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
            * {{ box-sizing: border-box; }}
            body {{
                margin: 0;
                padding: 0;
                background-color: #0e1117;
                color: #e6edf3;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            }}
            .app-frame {{
                max-width: 720px;
                margin: 0 auto;
                padding: 2px;
            }}
            .summary-card {{
                background-color: #111622;
                border: 1px solid #242c3d;
                border-radius: 10px;
                padding: 9px 12px;
                margin-bottom: 8px;
                font-size: 12.5px;
                line-height: 1.5;
                color: #b8c2d1;
            }}
            .summary-card b {{ color: #f8fafc; }}
            .summary-card .hl-red {{ color: #f87171; }}
            .summary-card .hl-yellow {{ color: #facc15; }}
            .summary-card .hl-cyan {{ color: #22d3ee; }}
            .code-tag {{
                background: #1d2536;
                border: 1px solid #303b52;
                padding: 0 5px;
                border-radius: 4px;
                font-family: monospace;
                font-size: 11.5px;
                color: #e2e8f0;
            }}
            /* --- MAPA KAFELKÓW --- */
            .heatmap-card {{
                background-color: #111622;
                border: 1px solid #242c3d;
                border-radius: 10px;
                padding: 10px;
                margin-bottom: 8px;
            }}
            .legend {{
                display: flex;
                flex-wrap: wrap;
                gap: 11px;
                font-size: 11px;
                color: #cbd5e1;
                margin-bottom: 8px;
                align-items: center;
            }}
            .leg-item {{
                display: inline-flex;
                align-items: center;
                gap: 5px;
            }}
            .leg-box {{
                width: 10px;
                height: 10px;
                border-radius: 2px;
                display: inline-block;
            }}
            .grid {{
                display: grid;
                grid-template-columns: repeat({cols_per_row}, minmax(0, 1fr));
                gap: 3px;
            }}
            .tile {{
                height: 16px;
                border-radius: 2px;
                background-color: #1f2738;
            }}
            .t-miss {{ background-color: #1f2738; }}
            .t-cyan {{ background-color: #22d3ee; box-shadow: 0 0 5px rgba(34,211,238,0.65); }}
            .t-red {{ background-color: #ef4444; box-shadow: 0 0 5px rgba(239,68,68,0.65); }}
            .t-yellow {{ background-color: #facc15; box-shadow: 0 0 4px rgba(250,204,21,0.55); }}
            .t-green {{ background-color: #16a34a; opacity: 0.75; }}

            /* --- TABELA MOBILNA --- */
            .tbl-wrap {{
                background-color: #0e121b;
                border: 1px solid #242c3d;
                border-radius: 10px;
                overflow-y: auto;
                max-height: 660px;
            }}
            table {{
                width: 100%;
                border-collapse: collapse;
                table-layout: fixed;
            }}
            thead {{
                position: sticky;
                top: 0;
                z-index: 10;
                background-color: #141926;
                border-bottom: 1px solid #2d3648;
            }}
            th {{
                padding: 8px 3px;
                font-size: 11.5px;
                font-weight: 700;
                color: #facc15;
                text-align: center;
            }}
            th.th-los {{ width: 22%; text-align: left; padding-left: 9px; }}
            th.th-tri {{ width: 35%; }}
            th.th-wyn {{ width: 15%; }}
            th.th-odst {{ width: 14%; }}
            th.th-45 {{ width: 14%; }}

            tbody tr {{ border-bottom: 1px solid #1b2130; }}
            td {{
                padding: 6px 2px;
                text-align: center;
                vertical-align: middle;
            }}
            td.col-los {{ text-align: left; padding-left: 8px; }}
            .los-id {{
                font-size: 12px;
                font-weight: 700;
                color: #f1f5f9;
                line-height: 1.15;
            }}
            .los-tm {{
                font-size: 10px;
                color: #7c8798;
                line-height: 1.25;
            }}
            .meta-chip {{
                background: #272145;
                color: #c4b5fd;
                font-size: 9px;
                padding: 0 3px;
                border-radius: 3px;
                font-weight: 700;
            }}

            /* Wiersze */
            tr.row-norm {{ background-color: #0f131d; }}
            tr.row-next {{
                background: linear-gradient(90deg, rgba(0,170,255,0.18) 0%, rgba(17,24,39,0.95) 100%);
                border-left: 3px solid #00aaff;
                border-bottom: 1px solid #2b456b;
            }}
            tr.row-cyan {{
                background: linear-gradient(90deg, rgba(6,182,212,0.34) 0%, rgba(14,74,95,0.18) 100%);
                border-left: 3px solid #22d3ee;
            }}
            tr.row-red {{
                background: linear-gradient(90deg, rgba(220,38,38,0.40) 0%, rgba(100,20,24,0.22) 100%);
                border-left: 3px solid #ef4444;
            }}
            tr.row-yellow {{
                background: linear-gradient(90deg, rgba(202,138,4,0.34) 0%, rgba(113,63,18,0.18) 100%);
                border-left: 3px solid #facc15;
            }}
            tr.row-green {{
                background: linear-gradient(90deg, rgba(22,101,52,0.30) 0%, rgba(14,48,32,0.16) 100%);
                border-left: 3px solid #16a34a;
            }}
            tr.row-night td {{
                background-color: #1c1630;
                color: #c4b5fd;
                font-size: 10.5px;
                font-weight: 600;
                padding: 4px 6px;
            }}

            /* Dwójka | #3 */
            .tri-wrap {{
                display: inline-flex;
                align-items: center;
                justify-content: center;
                gap: 4px;
            }}
            .pair-group {{
                display: inline-flex;
                gap: 3px;
                padding-right: 5px;
                border-right: 1px dashed #475569;
            }}
            .pill {{
                display: inline-flex;
                align-items: center;
                justify-content: center;
                min-width: 27px;
                height: 22px;
                padding: 0 3px;
                border-radius: 5px;
                font-size: 11.5px;
                font-weight: 700;
                font-variant-numeric: tabular-nums;
            }}
            .pill-miss {{
                background-color: #1b2232;
                border: 1px solid #2e384d;
                color: #8f9bb0;
                font-weight: 600;
            }}
            .pill-hit-pair-full {{
                background-color: #15803d;
                border: 1.5px solid #fde047;
                color: #ffffff;
                box-shadow: 0 0 6px rgba(74,222,128,0.5);
            }}
            .pill-hit-pair-part {{
                background-color: #14532d;
                border: 1px solid #4ade80;
                color: #dcfce7;
            }}
            .pill-hit-3 {{
                background-color: #0e7490;
                border: 1.5px solid #22d3ee;
                color: #ecfeff;
            }}
            .pill-next-pair {{
                background-color: #0284c7;
                border: 1.5px solid #7dd3fc;
                color: #ffffff;
            }}
            .pill-next-3 {{
                background-color: #1e293b;
                border: 1.5px dashed #94a3b8;
                color: #e2e8f0;
            }}

            /* Kolumna Wynik */
            .badge {{
                display: inline-block;
                padding: 2px 6px;
                border-radius: 5px;
                font-size: 11px;
                font-weight: 800;
                line-height: 1.2;
            }}
            .b-cyan {{ background-color: #22d3ee; color: #042029; }}
            .b-red {{ background-color: #ef4444; color: #ffffff; }}
            .b-green {{ background-color: #16a34a; color: #ecfdf5; }}
            .b-green-dim {{ background-color: #166534; color: #bbf7d0; font-size: 10px; }}
            .b-next {{ background-color: #0284c7; color: #ffffff; font-size: 10px; }}
            .wyn-dim {{ color: #64748b; font-size: 11.5px; font-weight: 500; }}
            .wyn-part {{ color: #86efac; font-size: 11.5px; font-weight: 600; }}
            .wyn-yellow {{ color: #fde047; font-size: 11.5px; font-weight: 700; }}
            .sub-pair {{ font-size: 9px; color: #cbd5e1; line-height: 1.1; margin-top: 1px; }}
            .sub-t2 {{ font-size: 9px; color: #e2e8f0; margin-top: 1px; }}

            /* Kolumna Odstęp */
            .odst-traf {{ color: #4ade80; font-size: 11px; font-weight: 800; }}
            .odst-yellow {{ color: #facc15; font-size: 12px; font-weight: 800; }}
            .odst-num {{ color: #94a3b8; font-size: 12px; font-weight: 600; }}
            .odst-next {{ color: #38bdf8; font-size: 10px; font-weight: 800; line-height: 1.1; }}
            .odst-next-sub {{ color: #94a3b8; font-size: 9.5px; line-height: 1.1; }}
            .odst-next-warn {{ color: #facc15; font-size: 9.5px; font-weight: 800; line-height: 1.1; }}

            /* Kolumna #4|5 */
            .col-45 {{
                font-size: 11px;
                font-variant-numeric: tabular-nums;
                white-space: nowrap;
            }}
            .n45-dim {{ color: #7c8798; font-weight: 500; }}
            .n45-hit {{ color: #4ade80; font-weight: 800; }}
            .n45-next {{ color: #cbd5e1; font-weight: 700; }}
            .sep {{ color: #475569; margin: 0 2px; }}
        </style>
    </head>
    <body>
        <div class="app-frame">
            <div class="summary-card">{summary_html}</div>
            <div class="heatmap-card">
                <div class="legend">
                    <span class="leg-item"><span class="leg-box" style="background:#ef4444;"></span>2/2 (Główna dwójka)</span>
                    <span class="leg-item"><span class="leg-box" style="background:#22d3ee;"></span>3/3&#9733;</span>
                    <span class="leg-item"><span class="leg-box" style="background:#facc15;"></span>{yellow_legend_lbl}</span>
                    <span class="leg-item"><span class="leg-box" style="background:#16a34a; opacity:0.8;"></span>2/3 (bez pełnej pary)</span>
                </div>
                <div class="grid">
                    {''.join(tiles_html)}
                </div>
            </div>

            <div class="tbl-wrap">
                <table>
                    <thead>
                        <tr>
                            <th class="th-los">Los.</th>
                            <th class="th-tri">Dwójka | #3</th>
                            <th class="th-wyn">Wyn.</th>
                            <th class="th-odst">{odst_header}</th>
                            <th class="th-45">#4|5</th>
                        </tr>
                    </thead>
                    <tbody>
                        {''.join(rows_html)}
                    </tbody>
                </table>
            </div>
        </div>
    </body>
    </html>
    """
    n_grid_rows = (total_n + cols_per_row - 1) // cols_per_row
    heatmap_height = 52 + n_grid_rows * 19
    summary_height = 68
    components.html(full_html, height=summary_height + heatmap_height + 685, scrolling=False)


# =====================================================================
# KOMPAKTOWY NAGŁÓWEK I POBRANIE DANYCH
# =====================================================================
hdr_left, hdr_right = st.columns([0.78, 0.22], vertical_alignment="center")
with hdr_right:
    if st.button("🔄 Odśwież dane (1500)", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

df, status_msg = fetch_keno_full_history(target_draws=1500)

with hdr_left:
    st.markdown("### 🎯 Panel Analityczny Keno 1500 — Główna Dwójka 2/2 i Zakresy")
    st.caption(status_msg)

if df.empty:
    st.error(status_msg)
    st.stop()

last_draw = df.iloc[-1]
next_draw_id = int(last_draw["draw_id"]) + 1
next_time_label = get_next_draw_time_label(last_draw["draw_time"])
next_time_short = get_next_draw_time_short(last_draw["draw_time"])
numbers_str_last = ", ".join(f"{n:02d}" for n in last_draw["numbers_list"])

st.info(
    f"Ostatnie losowanie: **#{last_draw['draw_id']}** "
    f"({last_draw['draw_date'] + ' ' if last_draw['draw_date'] else ''}godz. **{last_draw['draw_time']}**) | "
    f"**{numbers_str_last}**  \n"
    f"⏭️ Następne: **#{next_draw_id}** — godz. **{next_time_label}**"
)

# =====================================================================
# PANEL KONFIGURACJI ALGORYTMU
# =====================================================================
with st.expander("⚙️ Konfiguracja Algorytmu, Przerwy Nocnej (23:54➔06:30) i Meta-Selektora", expanded=False):
    c1, c2, c3 = st.columns([1.2, 1.1, 1.1])
    with c1:
        strategy_label = st.radio(
            "Metoda typowania liczb w oknie W:",
            options=[
                "Hybryda: Pozycje T+1 + Częstotliwość (zalecana)",
                "Czyste Pozycje T+1 (jak w oryginalnym pliku)",
                "Częstotliwość liczb (Hot Numbers w oknie W)",
            ],
            index=0,
        )
        strategy_map = {
            "Hybryda: Pozycje T+1 + Częstotliwość (zalecana)": ("hybrid", "Hyb"),
            "Czyste Pozycje T+1 (jak w oryginalnym pliku)": ("pure_pos", "Poz"),
            "Częstotliwość liczb (Hot Numbers w oknie W)": ("hot", "Hot"),
        }
        strategy_key, strategy_short = strategy_map[strategy_label]
        unbiased_tiebreak = st.checkbox(
            "Neutralne rozstrzyganie remisów (bez faworyzowania niskich liczb)",
            value=True,
            help="Przy dokładnym remisie nie wybiera automatycznie najniższych numerów z pozycji pos_1..pos_20.",
        )

    with c2:
        horizon_choice = st.radio(
            "Horyzont wyboru najlepszego zakresu:",
            options=[
                "1 kolejne losowanie (T+1)",
                "2 kolejne losowania (T+1 lub T+2)",
            ],
            index=0,
        )
        use_t2 = horizon_choice.startswith("2 kolejne")

        optimize_goal = st.selectbox(
            "Kryterium wyboru najlepszego zakresu:",
            options=[
                "Złożone: Najlepsza trafialność 2/2 + premia za 3/3",
                "Maksymalna trafialność 2/2 (%)",
                "Maksymalna trafialność 3/3 (%)",
            ],
            index=0,
        )

    with c3:
        respect_night_break = st.checkbox(
            "Uwzględniaj przerwę nocną (23:54 ➔ 06:30)",
            value=True,
        )
        strict_session_window = st.checkbox(
            "Resetuj okna W na starcie dnia (06:30)",
            value=True,
            disabled=not respect_night_break,
            help="Dla Z25 pomija pierwsze 24 losowania poranne (~1h36m), stąd mniejsza liczba prób niż w Z3.",
        )
        meta_lookback = st.selectbox(
            "Okno oceny dynamicznego Meta-Selektora (out-of-sample):",
            options=[50, 100, 150, 200],
            index=1,
            format_func=lambda x: f"Ost. {x} zakończonych prób",
        )

# Uruchomienie pełnego backtestu + Meta-Selektor out-of-sample
df_summary, detailed_by_window, meta_info = run_backtest_all_windows(
    df=df,
    windows=TEST_WINDOWS,
    strategy=strategy_key,
    respect_night_break=respect_night_break,
    strict_session_window=strict_session_window,
    unbiased_tiebreak=unbiased_tiebreak,
    meta_lookback=int(meta_lookback),
    use_t2=use_t2,
    optimize_goal=optimize_goal,
)

if df_summary.empty:
    st.warning("Za mało losowań do uruchomienia analizy dla wybranych zakresów.")
    st.stop()

if optimize_goal.startswith("Złożone"):
    sort_col = "Score 2-los." if use_t2 else "Score T+1"
    secondary_col = "% 2/2 (T+1/T+2)" if use_t2 else "% 2/2 (T+1)"
elif optimize_goal.startswith("Maksymalna trafialność 2/2"):
    sort_col = "% 2/2 (T+1/T+2)" if use_t2 else "% 2/2 (T+1)"
    secondary_col = "% 3/3 (T+1/T+2)" if use_t2 else "% 3/3 (T+1)"
else:
    sort_col = "% 3/3 (T+1/T+2)" if use_t2 else "% 3/3 (T+1)"
    secondary_col = "% 2/2 (T+1/T+2)" if use_t2 else "% 2/2 (T+1)"

df_ranked_fixed = df_summary.sort_values(
    by=[sort_col, secondary_col], ascending=[False, False]
).reset_index(drop=True)

best_label = df_ranked_fixed.iloc[0]["Zakres"]
best_w = int(best_label[1:])
best_info = detailed_by_window[best_w]
best_top5 = best_info["next_top5"]

# Tabela rankingowa z dołączonym na końcu wierszem META (test out-of-sample)
if meta_info is not None:
    df_meta_row = pd.DataFrame([build_summary_row("META", meta_info, is_meta=True)])
    df_ranked_display = pd.concat([df_ranked_fixed, df_meta_row], ignore_index=True)
else:
    df_ranked_display = df_ranked_fixed.copy()

# Konsensus Top 3 stałych zakresów
top3_labels = df_ranked_fixed["Zakres"].head(3).tolist()
top3_windows = [int(lbl[1:]) for lbl in top3_labels]
consensus_scores = {}
for rank_i, w_cand in enumerate(top3_windows):
    weight_w = 3 - rank_i
    for pos_i, num_val in enumerate(detailed_by_window[w_cand]["next_top5"][:3]):
        consensus_scores[num_val] = consensus_scores.get(num_val, 0) + weight_w * (3 - pos_i)
consensus_top2 = [x[0] for x in sorted(consensus_scores.items(), key=lambda x: (-x[1], x[0]))[:2]]

# =====================================================================
# KARTA PREDYKCJI: 2 GŁÓWNE LICZBY NA KOLEJNE LOSOWANIE
# =====================================================================
if use_t2:
    m_22, m_33 = best_info["pct_2_2_t2"], best_info["pct_3_3_t2"]
    b_22, b_33 = PROB_2_2_T2, PROB_3_3_T2
    gap_now_22 = best_info["gap_2_2_t2"]["current_gap"]
    gap_avg_22 = best_info["gap_2_2_t2"]["avg_gap"]
    gap_now_33 = best_info["gap_3_3_t2"]["current_gap"]
else:
    m_22, m_33 = best_info["pct_2_2_t1"], best_info["pct_3_3_t1"]
    b_22, b_33 = PROB_2_2_T1, PROB_3_3_T1
    gap_now_22 = best_info["gap_2_2_t1"]["current_gap"]
    gap_avg_22 = best_info["gap_2_2_t1"]["avg_gap"]
    gap_now_33 = best_info["gap_3_3_t1"]["current_gap"]

alert_badge_html = (
    f"<span style='background:#facc15; color:#1c1503; font-size:11px; font-weight:800; "
    f"padding:2px 8px; border-radius:999px; margin-left:6px;'>&#9888; ODST. 2/2: {gap_now_22} (&gt;12)</span>"
    if gap_now_22 > 12
    else ""
)

pred_col1, pred_col2, pred_col3 = st.columns([1.35, 1.0, 1.2], vertical_alignment="center")

with pred_col1:
    st.markdown(
        f"""
        <div style="background: linear-gradient(135deg, #132238 0%, #0d1626 100%);
                    border: 2px solid #00aaff; border-radius: 12px; padding: 14px 16px; text-align: center;">
            <div style="color: #93c5fd; font-size: 13px; margin-bottom: 6px;">
                NAJLEPSZY ZAKRES: <b>Z{best_w}</b> ({horizon_choice}) {alert_badge_html}
            </div>
            <div style="display: flex; justify-content: center; gap: 14px; margin: 10px 0;">
                <div style="width: 62px; height: 62px; border-radius: 50%; background: #00aaff;
                            color: #0b101b; font-size: 26px; font-weight: 800;
                            display: flex; align-items: center; justify-content: center;
                            box-shadow: 0 0 12px rgba(0,170,255,0.65);">
                    {best_top5[0]:02d}
                </div>
                <div style="width: 62px; height: 62px; border-radius: 50%; background: #00aaff;
                            color: #0b101b; font-size: 26px; font-weight: 800;
                            display: flex; align-items: center; justify-content: center;
                            box-shadow: 0 0 12px rgba(0,170,255,0.65);">
                    {best_top5[1]:02d}
                </div>
                <div style="width: 50px; height: 50px; border-radius: 50%; background: #1e2a3d;
                            border: 2px dashed #22d3ee; color: #22d3ee; font-size: 18px; font-weight: 700;
                            display: flex; align-items: center; justify-content: center; align-self: center;"
                     title="3. liczba do Trójki">
                    {best_top5[2]:02d}
                </div>
            </div>
            <div style="color: #e2e8f0; font-size: 13.5px; margin-top: 4px;">
                <b>Dwójka (#1+#2):</b> <span style="color:#7dd3fc;">{best_top5[0]:02d}, {best_top5[1]:02d}</span>
                &nbsp;|&nbsp; <b>#3:</b> {best_top5[2]:02d}
                &nbsp;|&nbsp; <b>#4|5:</b> {best_top5[3]:02d}|{best_top5[4]:02d}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with pred_col2:
    st.metric(
        f"Trafialność 2/2 (Z{best_w})",
        f"{m_22:.2f}%",
        delta=f"{m_22 - b_22:+.2f} pp vs losowe ({b_22:.2f}%)",
    )
    st.metric(
        f"Trafialność 3/3 (Z{best_w})",
        f"{m_33:.2f}%",
        delta=f"{m_33 - b_33:+.2f} pp vs losowe ({b_33:.2f}%)",
    )

with pred_col3:
    st.metric(
        "Aktualny odstęp 2/2 (liczba pudeł)",
        f"{gap_now_22} los.",
        delta=f"Śr.: {fmt_opt(gap_avg_22)} | Akt. 3/3: {gap_now_33}",
        delta_color="off",
    )
    meta_txt = (
        f"  \n**META ({meta_lookback}g, out-of-sample):** wybiera **`Z{meta_info['next_chosen_w']}`** → "
        f"`{meta_info['next_top5'][0]:02d}, {meta_info['next_top5'][1]:02d}` "
        f"(`{meta_info['pct_2_2_t2' if use_t2 else 'pct_2_2_t1']:.2f}%`)"
        if meta_info is not None
        else ""
    )
    st.markdown(
        f"**Konsensus Top 3** (`{', '.join(top3_labels)}`): "
        f"**`{consensus_top2[0]:02d}`**, **`{consensus_top2[1]:02d}`**"
        + meta_txt
    )

# =====================================================================
# ZAKŁADKI GŁÓWNE
# =====================================================================
tab_mobile, tab_rank, tab_gaps, tab_table1500 = st.tabs([
    "🔥 1. Mapa i Tabela Dwójki 2/2 (Mobile)",
    "📊 2. Ranking Zakresów (3..25 + META)",
    "⏱️ 3. Statystyki Odstępów",
    "📋 4. Tabela 1500 Losowań",
])

# ---------------------------------------------------------------------
# ZAKŁADKA 1: MAPA KAFELKÓW + TABELA GŁÓWNEJ DWÓJKI 2/2 (ŻÓŁTY > 12)
# ---------------------------------------------------------------------
with tab_mobile:
    mc_p1, mc_p2, mc_p3, mc_p4 = st.columns([0.75, 0.75, 1.0, 0.85])
    with mc_p1:
        thresh_2 = int(
            st.number_input(
                "Żółty alert 2/2 (powyżej):",
                min_value=3,
                max_value=80,
                value=12,
                step=1,
            )
        )
    with mc_p2:
        thresh_3 = int(
            st.number_input(
                "Żółty alert 2+/3 (powyżej):",
                min_value=2,
                max_value=40,
                value=10,
                step=1,
            )
        )
    with mc_p3:
        selector_options = [int(lbl[1:]) for lbl in df_ranked_fixed["Zakres"].tolist()]
        if meta_info is not None:
            selector_options.append("META")

        def fmt_sel_opt(opt):
            if opt == "META":
                return f"META (auto Z{meta_info['next_chosen_w']}, out-of-sample)"
            return f"Z{opt} ({opt} los.)" + (" ⭐ Najlepszy" if opt == best_w else "")

        selected_w_mobile = st.selectbox(
            "Zakres do podglądu:",
            options=selector_options,
            index=0,
            format_func=fmt_sel_opt,
            key="mobile_w_sel",
        )
    with mc_p4:
        n_games_opt = st.selectbox(
            "Liczba gier na mapie:",
            options=[100, 200, 300, 500, 1500],
            index=2,
            format_func=lambda x: "Wszystkie (do 1500)" if x == 1500 else f"Ost. {x} gier",
        )

    track_mode = st.radio(
        "Tryb tabeli i liczenia odstępu:",
        options=["pair", "triple"],
        index=0,
        horizontal=True,
        format_func=lambda m: (
            f"🔴 Główna dwójka 2/2 (#1+#2, żółty alert >{thresh_2})"
            if m == "pair"
            else f"🟢 Trójka 2+/3 (żółty alert >{thresh_3})"
        ),
        key="mobile_track_mode",
    )

    target_w_data = meta_info if selected_w_mobile == "META" else detailed_by_window[selected_w_mobile]

    render_heatmap_and_mobile_table(
        w_data=target_w_data,
        use_t2=use_t2,
        track_mode=track_mode,
        threshold_2=thresh_2,
        threshold_3=thresh_3,
        n_games=int(n_games_opt),
        next_draw_id=next_draw_id,
        next_time_short=next_time_short,
        strategy_short=strategy_short,
    )

# ---------------------------------------------------------------------
# ZAKŁADKA 2: RANKING ZAKRESÓW + ZGRUPOWANE WYKRESY ALTAIR
# ---------------------------------------------------------------------
with tab_rank:
    st.subheader("Porównanie skuteczności zakresów (od początku 1500 losowań)")
    st.caption(
        f"Baza losowa Keno (20/70): "
        f"**T+1**: 2/2 = **{PROB_2_2_T1:.2f}%**, 3/3 = **{PROB_3_3_T1:.2f}%** | "
        f"**2 kolejne losowania (T+1 lub T+2)**: 2/2 = **{PROB_2_2_T2:.2f}%**, 3/3 = **{PROB_3_3_T2:.2f}%** | "
        f"**suma T+1∪T+2**: ~**{PROB_UNION_2_2_T2:.2f}%**. "
        f"Odstępy podano jako liczbę kolejnych pudeł (0 = trafienie po trafieniu). "
        f"Wiersz **META** pokazuje wynik uczciwego testu out-of-sample (wybór najlepszego W z ost. {meta_lookback} prób)."
    )

    display_cols = [
        "Zakres",
        "Próby T+1",
        "Traf. 2/2 (T+1)",
        "% 2/2 (T+1)",
        "z 2/2 (T+1)",
        "Traf. 3/3 (T+1)",
        "% 3/3 (T+1)",
        "Akt. odst. 2/2",
        "Śr. odst. 2/2",
        "Max odst. 2/2",
        "% 2/2 (T+1/T+2)",
        "% 3/3 (T+1/T+2)",
        "% 2/2 (suma T+1∪T+2)",
        "Akt. odst. 2/2 (2-los.)",
        "Dwójka #1+#2",
        "#3",
        "#4|5",
    ]

    def style_ranking_rows(row):
        if row["Zakres"] == "META":
            return ["background-color: rgba(124, 58, 237, 0.22);"] * len(row)
        if row["Zakres"] == best_label:
            return ["background-color: rgba(0, 170, 255, 0.18);"] * len(row)
        return [""] * len(row)

    styled_df = df_ranked_display[display_cols].style.apply(style_ranking_rows, axis=1)

    st.dataframe(
        styled_df,
        hide_index=True,
        use_container_width=True,
        height=495,
        column_config={
            "Zakres": st.column_config.TextColumn("Zakres", width="small"),
            "Próby T+1": st.column_config.NumberColumn("Próby", format="%d", width="small"),
            "Traf. 2/2 (T+1)": st.column_config.NumberColumn("2/2 szt.", format="%d", width="small"),
            "% 2/2 (T+1)": st.column_config.NumberColumn("% 2/2 T+1", format="%.2f%%", width="small"),
            "z 2/2 (T+1)": st.column_config.NumberColumn("z-score", format="%+.2f", width="small"),
            "Traf. 3/3 (T+1)": st.column_config.NumberColumn("3/3 szt.", format="%d", width="small"),
            "% 3/3 (T+1)": st.column_config.NumberColumn("% 3/3 T+1", format="%.2f%%", width="small"),
            "Akt. odst. 2/2": st.column_config.NumberColumn("Akt. odst.", format="%d", width="small"),
            "Śr. odst. 2/2": st.column_config.NumberColumn("Śr. odst.", format="%.1f", width="small"),
            "Max odst. 2/2": st.column_config.NumberColumn("Max odst.", format="%d", width="small"),
            "% 2/2 (T+1/T+2)": st.column_config.NumberColumn("% 2/2 (2-los.)", format="%.2f%%", width="small"),
            "% 3/3 (T+1/T+2)": st.column_config.NumberColumn("% 3/3 (2-los.)", format="%.2f%%", width="small"),
            "% 2/2 (suma T+1∪T+2)": st.column_config.NumberColumn("Suma T+1∪T+2", format="%.2f%%", width="small"),
            "Akt. odst. 2/2 (2-los.)": st.column_config.NumberColumn("Akt. 2-los.", format="%d", width="small"),
            "Dwójka #1+#2": st.column_config.TextColumn("Dwójka", width="small"),
            "#3": st.column_config.TextColumn("#3", width="small"),
            "#4|5": st.column_config.TextColumn("#4|5", width="small"),
        },
    )

    # Dane do wykresów Altair (słupki OBOK siebie, porządek rosnący Z3..Z25 + META)
    chart_base = df_summary.copy()
    chart_order = [f"Z{w}" for w in TEST_WINDOWS if f"Z{w}" in chart_base["Zakres"].values]
    if meta_info is not None:
        chart_base = pd.concat(
            [chart_base, pd.DataFrame([build_summary_row("META", meta_info, is_meta=True)])],
            ignore_index=True,
        )
        chart_order.append("META")

    def build_grouped_altair_chart(df_src, col_t1, col_t2, title_y, base_t1, base_t2):
        melted = df_src.melt(
            id_vars=["Zakres"],
            value_vars=[col_t1, col_t2],
            var_name="Horyzont",
            value_name="Procent",
        )
        label_map = {col_t1: "T+1 (1 los.)", col_t2: "T+1/T+2 (2 los.)"}
        melted["Horyzont"] = melted["Horyzont"].map(label_map)

        bars = (
            alt.Chart(melted)
            .mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2)
            .encode(
                x=alt.X("Zakres:N", sort=chart_order, title="Zakres"),
                xOffset=alt.XOffset("Horyzont:N", sort=["T+1 (1 los.)", "T+1/T+2 (2 los.)"]),
                y=alt.Y("Procent:Q", title=title_y),
                color=alt.Color(
                    "Horyzont:N",
                    scale=alt.Scale(
                        domain=["T+1 (1 los.)", "T+1/T+2 (2 los.)"],
                        range=["#38bdf8", "#f97316"],
                    ),
                    legend=alt.Legend(orient="top", title=None),
                ),
                tooltip=["Zakres:N", "Horyzont:N", alt.Tooltip("Procent:Q", format=".2f")],
            )
        )

        ref_df = pd.DataFrame([
            {"val": base_t1, "Opis": f"Baza losowa T+1 ({base_t1:.2f}%)"},
            {"val": base_t2, "Opis": f"Baza losowa 2-los. ({base_t2:.2f}%)"},
        ])
        rules = (
            alt.Chart(ref_df)
            .mark_rule(strokeDash=[5, 4], strokeWidth=1.5)
            .encode(
                y="val:Q",
                color=alt.Color(
                    "Opis:N",
                    scale=alt.Scale(
                        domain=[ref_df.iloc[0]["Opis"], ref_df.iloc[1]["Opis"]],
                        range=["#7dd3fc", "#fdba74"],
                    ),
                    legend=alt.Legend(orient="bottom", title=None),
                ),
                tooltip=["Opis:N"],
            )
        )
        return (bars + rules).properties(height=300)

    ch1, ch2 = st.columns(2)
    with ch1:
        st.markdown("**Skuteczność 2/2 (%) — T+1 vs T+1/T+2**")
        st.altair_chart(
            build_grouped_altair_chart(
                chart_base,
                "% 2/2 (T+1)",
                "% 2/2 (T+1/T+2)",
                "Trafialność 2/2 (%)",
                PROB_2_2_T1,
                PROB_2_2_T2,
            ),
            use_container_width=True,
        )
    with ch2:
        st.markdown("**Skuteczność 3/3 (%) — T+1 vs T+1/T+2**")
        st.altair_chart(
            build_grouped_altair_chart(
                chart_base,
                "% 3/3 (T+1)",
                "% 3/3 (T+1/T+2)",
                "Trafialność 3/3 (%)",
                PROB_3_3_T1,
                PROB_3_3_T2,
            ),
            use_container_width=True,
        )

# ---------------------------------------------------------------------
# ZAKŁADKA 3: STATYSTYKI ODSTĘPÓW (UJEDNOLICONE = LICZBA PUDEŁ)
# ---------------------------------------------------------------------
with tab_gaps:
    st.subheader("Szczegółowa analiza odstępów między trafieniami")
    st.caption(
        "Wszystkie wartości oznaczają **liczbę kolejnych pudeł** (losowań bez trafienia) po ostatnim trafieniu; "
        "`0` oznacza dwa trafienia pod rząd."
    )

    gap_sel_options = [int(lbl[1:]) for lbl in df_ranked_fixed["Zakres"].tolist()]
    if meta_info is not None:
        gap_sel_options.append("META")

    inspect_w = st.selectbox(
        "Wybierz zakres do analizy odstępów:",
        options=gap_sel_options,
        index=0,
        format_func=lambda x: (
            "META (auto, out-of-sample)"
            if x == "META"
            else f"Zakres Z{x} ({x} losowań)" + (" ⭐ (Najlepszy)" if x == best_w else "")
        ),
        key="gaps_w_sel",
    )

    w_data = meta_info if inspect_w == "META" else detailed_by_window[inspect_w]
    g2_t1 = w_data["gap_2_2_t1"]
    g3_t1 = w_data["gap_3_3_t1"]
    gp_t1 = w_data["gap_2plus_t1"]
    g2_t2 = w_data["gap_2_2_t2"]
    g3_t2 = w_data["gap_3_3_t2"]

    gap_summary_df = pd.DataFrame([
        {
            "Wariant": "Główna dwójka 2/2 (T+1)",
            "Trafienia": g2_t1["hits"],
            "Skuteczność": f"{w_data['pct_2_2_t1']:.2f}%",
            "Akt. odst.": g2_t1["current_gap"],
            "Śr. odst.": fmt_opt(g2_t1["avg_gap"]),
            "Śr. losowa": f"{EXP_MISS_2_2_T1:.1f}",
            "Mediana": fmt_opt(g2_t1["median_gap"]),
            "Min": fmt_opt(g2_t1["min_gap"]),
            "Max": g2_t1["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g2_t1["last_gaps"])) or "-",
        },
        {
            "Wariant": "Trójka 3/3 (T+1)",
            "Trafienia": g3_t1["hits"],
            "Skuteczność": f"{w_data['pct_3_3_t1']:.2f}%",
            "Akt. odst.": g3_t1["current_gap"],
            "Śr. odst.": fmt_opt(g3_t1["avg_gap"]),
            "Śr. losowa": f"{EXP_MISS_3_3_T1:.1f}",
            "Mediana": fmt_opt(g3_t1["median_gap"]),
            "Min": fmt_opt(g3_t1["min_gap"]),
            "Max": g3_t1["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g3_t1["last_gaps"])) or "-",
        },
        {
            "Wariant": "Trójka 2+/3 (T+1)",
            "Trafienia": gp_t1["hits"],
            "Skuteczność": f"{(gp_t1['hits'] / w_data['trials_t1'] * 100.0) if w_data['trials_t1'] else 0:.2f}%",
            "Akt. odst.": gp_t1["current_gap"],
            "Śr. odst.": fmt_opt(gp_t1["avg_gap"]),
            "Śr. losowa": f"{EXP_MISS_2PLUS_T1:.1f}",
            "Mediana": fmt_opt(gp_t1["median_gap"]),
            "Min": fmt_opt(gp_t1["min_gap"]),
            "Max": gp_t1["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, gp_t1["last_gaps"])) or "-",
        },
        {
            "Wariant": "Główna dwójka 2/2 (T+1/T+2)",
            "Trafienia": g2_t2["hits"],
            "Skuteczność": f"{w_data['pct_2_2_t2']:.2f}%",
            "Akt. odst.": g2_t2["current_gap"],
            "Śr. odst.": fmt_opt(g2_t2["avg_gap"]),
            "Śr. losowa": f"{EXP_MISS_2_2_T2:.1f}",
            "Mediana": fmt_opt(g2_t2["median_gap"]),
            "Min": fmt_opt(g2_t2["min_gap"]),
            "Max": g2_t2["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g2_t2["last_gaps"])) or "-",
        },
        {
            "Wariant": "Trójka 3/3 (T+1/T+2)",
            "Trafienia": g3_t2["hits"],
            "Skuteczność": f"{w_data['pct_3_3_t2']:.2f}%",
            "Akt. odst.": g3_t2["current_gap"],
            "Śr. odst.": fmt_opt(g3_t2["avg_gap"]),
            "Śr. losowa": f"{EXP_MISS_3_3_T2:.1f}",
            "Mediana": fmt_opt(g3_t2["median_gap"]),
            "Min": fmt_opt(g3_t2["min_gap"]),
            "Max": g3_t2["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g3_t2["last_gaps"])) or "-",
        },
    ])

    st.dataframe(
        gap_summary_df,
        hide_index=True,
        use_container_width=True,
        column_config={
            "Wariant": st.column_config.TextColumn("Wariant", width="medium"),
            "Trafienia": st.column_config.NumberColumn("Traf.", format="%d", width="small"),
            "Skuteczność": st.column_config.TextColumn("Skut.", width="small"),
            "Akt. odst.": st.column_config.NumberColumn("Akt.", format="%d", width="small"),
            "Śr. odst.": st.column_config.TextColumn("Śr.", width="small"),
            "Śr. losowa": st.column_config.TextColumn("Losowa", width="small"),
            "Mediana": st.column_config.TextColumn("Med.", width="small"),
            "Min": st.column_config.TextColumn("Min", width="small"),
            "Max": st.column_config.NumberColumn("Max", format="%d", width="small"),
            "Ostatnie 10 odstępów": st.column_config.TextColumn("Ostatnie 10 odstępów", width="medium"),
        },
    )

    hits_22_only = [r for r in w_data["all_trials_log"] if r["hit_2_2_t1"]]
    if len(hits_22_only) >= 2:
        df_h = pd.DataFrame([
            {"target_id": str(r["target_id"]), "trial_idx": r["trial_idx"]}
            for r in hits_22_only
        ])
        df_h["Odstęp"] = df_h["trial_idx"].diff() - 1
        df_h = df_h.dropna(subset=["Odstęp"]).tail(50).reset_index(drop=True)
        df_h["Odstęp"] = df_h["Odstęp"].astype(int)

        w_lbl = "META" if inspect_w == "META" else f"Z{inspect_w}"
        st.markdown(f"**Ostatnie odstępy (liczba pudeł) między trafieniami głównej dwójki 2/2 (T+1) — {w_lbl}**")

        ids_order = df_h["target_id"].tolist()
        step_x = max(1, len(ids_order) // 10)
        tick_vals = ids_order[::step_x]

        line = (
            alt.Chart(df_h)
            .mark_line(point=True, color="#38bdf8", strokeWidth=2)
            .encode(
                x=alt.X(
                    "target_id:N",
                    sort=ids_order,
                    title="Losowanie trafienia 2/2",
                    axis=alt.Axis(values=tick_vals, labelAngle=-35),
                ),
                y=alt.Y("Odstęp:Q", title="Liczba pudeł przed trafieniem"),
                tooltip=["target_id:N", "Odstęp:Q"],
            )
        )
        alert_rule = (
            alt.Chart(pd.DataFrame({"y": [thresh_2], "Opis": [f"Żółty alert (>{thresh_2})"]}))
            .mark_rule(strokeDash=[6, 4], color="#facc15", strokeWidth=1.8)
            .encode(y="y:Q", tooltip=["Opis:N"])
        )
        avg_rule = (
            alt.Chart(pd.DataFrame({"y": [EXP_MISS_2_2_T1], "Opis": [f"Śr. losowa ({EXP_MISS_2_2_T1:.1f})"]}))
            .mark_rule(strokeDash=[3, 3], color="#94a3b8", strokeWidth=1.2)
            .encode(y="y:Q", tooltip=["Opis:N"])
        )
        st.altair_chart((line + alert_rule + avg_rule).properties(height=300), use_container_width=True)

# ---------------------------------------------------------------------
# ZAKŁADKA 4: PEŁNA TABELA 1500 LOSOWAŃ (DOMYŚLNIE 300 DLA MOBILNEGO)
# ---------------------------------------------------------------------
with tab_table1500:
    st.subheader(f"📋 Pełna Tabela Losowań Keno (załadowano: {len(df)} losowań)")
    st.caption(
        "⬜ **Biały kwadrat**: powtórka w T+1 (ta sama sesja dzienna) | "
        "🔴 **Czerwone kółko**: trafienie z T-1 | "
        "🌙 **Fioletowy pasek**: przerwa nocna po 23:54 do 06:30"
    )

    tc1, tc2 = st.columns([1.4, 0.8], vertical_alignment="center")
    with tc1:
        view_options = sorted(list(set([v for v in [100, 300, 500, 1000, len(df)] if v <= len(df)])))
        default_view_idx = view_options.index(300) if 300 in view_options else 0
        rows_to_show = st.radio(
            "Liczba wierszy widocznych w tabeli HTML:",
            options=view_options,
            index=default_view_idx,
            horizontal=True,
            format_func=lambda x: f"Wszystkie ({x})" if x == len(df) else f"Ostatnie {x}",
        )
    with tc2:
        export_cols = ["draw_id", "draw_date", "draw_time", "session_id", "night_break_before"] + [
            f"pos_{i}" for i in range(1, 21)
        ]
        csv_bytes = df[export_cols].iloc[::-1].to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label=f"⬇️ Pobierz pełne CSV ({len(df)} losowań)",
            data=csv_bytes,
            file_name=f"keno_{len(df)}_losowan.csv",
            mime="text/csv",
            use_container_width=True,
        )

    df_view = df.tail(rows_to_show).reset_index(drop=True)
    total_rows = len(df_view)
    headers_cols_html = "".join(f"<th class='c-pos'>{col_i}</th>" for col_i in range(1, 21))

    table_rows_html = []
    for idx in range(total_rows - 1, -1, -1):
        row = df_view.iloc[idx]
        d_id, d_date, d_time, sess_id = row["draw_id"], row["draw_date"], row["draw_time"], row["session_id"]
        nums = row["numbers_list"]

        if idx + 1 < total_rows and (
            (not respect_night_break) or (df_view.iloc[idx + 1]["session_id"] == sess_id)
        ):
            next_set = df_view.iloc[idx + 1]["numbers_set"]
        else:
            next_set = set()

        if idx - 1 >= 0 and (
            (not respect_night_break) or (df_view.iloc[idx - 1]["session_id"] == sess_id)
        ):
            prev_set = df_view.iloc[idx - 1]["numbers_set"]
        else:
            prev_set = set()

        cells_html = []
        for n in nums:
            is_src = n in next_set
            is_hit = n in prev_set
            if is_src and is_hit:
                cells_html.append(f"<td><span class='sq'><span class='ci-in'>{n:02d}</span></span></td>")
            elif is_src:
                cells_html.append(f"<td><span class='sq-only'>{n:02d}</span></td>")
            elif is_hit:
                cells_html.append(f"<td><span class='ci-only'>{n:02d}</span></td>")
            else:
                cells_html.append(f"<td><span class='dim'>{n:02d}</span></td>")

        table_rows_html.append(
            f"<tr>"
            f"<td class='c-id'>{d_id}</td>"
            f"<td class='c-dt'>{d_date}</td>"
            f"<td class='c-tm'>{d_time}</td>"
            f"{''.join(cells_html)}"
            f"</tr>"
        )

        if row["night_break_before"] and idx > 0:
            prev_row_time = df_view.iloc[idx - 1]["draw_time"]
            table_rows_html.append(
                f"<tr class='night-row'>"
                f"<td colspan='23'>&#127769; PRZERWA NOCNA ({prev_row_time} &#10140; {d_time}) — koniec sesji #{sess_id - 1}, start sesji #{sess_id}</td>"
                f"</tr>"
            )

    full_html_1500 = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <style>
            body {{ margin: 0; padding: 0; background-color: #0e1117; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
            .table-container {{ max-height: 680px; overflow-y: auto; overflow-x: auto; border: 1px solid #333945; border-radius: 8px; }}
            table {{ width: 100%; border-collapse: collapse; }}
            thead {{ position: sticky; top: 0; background-color: #161922; z-index: 10; border-bottom: 2px solid #333945; }}
            th {{ padding: 7px 4px; text-align: left; color: #e6e6e6; font-size: 11px; }}
            th.c-pos {{ text-align: center; color: #4da6ff; width: 30px; border-right: 1px solid #2a2e39; }}
            tr {{ border-bottom: 1px solid #232731; }}
            td {{ padding: 3px 2px; text-align: center; border-right: 1px solid #20242e; }}
            td.c-id {{ padding: 5px 6px; text-align: left; font-weight: bold; color: #ffffff; white-space: nowrap; font-size: 11px; }}
            td.c-dt {{ padding: 5px 4px; text-align: left; color: #7c8698; white-space: nowrap; font-size: 10px; }}
            td.c-tm {{ padding: 5px 5px; text-align: left; color: #9da3af; white-space: nowrap; font-size: 11px; }}
            .dim {{ color: #a8b0c0; font-size: 11px; }}
            .sq {{ display:inline-flex; align-items:center; justify-content:center; width:26px; height:26px; border:2px solid #ffffff; border-radius:4px; box-sizing:border-box; }}
            .ci-in {{ display:inline-flex; align-items:center; justify-content:center; width:20px; height:20px; border:2px solid #ff3333; border-radius:50%; background:rgba(255,51,51,0.3); color:#ff5555; font-weight:bold; font-size:11px; box-sizing:border-box; }}
            .sq-only {{ display:inline-flex; align-items:center; justify-content:center; width:26px; height:26px; border:2px solid #ffffff; border-radius:4px; background:rgba(255,255,255,0.08); color:#ffffff; font-weight:bold; font-size:11px; box-sizing:border-box; }}
            .ci-only {{ display:inline-flex; align-items:center; justify-content:center; width:24px; height:24px; border:2px solid #ff3333; border-radius:50%; background:rgba(255,51,51,0.25); color:#ff5555; font-weight:bold; font-size:11px; box-sizing:border-box; }}
            tr.night-row td {{ background-color: #211938; color: #c7a6ff; font-weight: 600; font-size: 11px; padding: 6px; text-align: center; border-top: 1px solid #593ea8; border-bottom: 1px solid #593ea8; }}
        </style>
    </head>
    <body>
        <div class="table-container">
            <table>
                <thead>
                    <tr>
                        <th style="width: 72px;">Nr</th>
                        <th style="width: 70px;">Data</th>
                        <th style="width: 48px;">Czas</th>
                        {headers_cols_html}
                    </tr>
                </thead>
                <tbody>
                    {''.join(table_rows_html)}
                </tbody>
            </table>
        </div>
    </body>
    </html>
    """
    components.html(full_html_1500, height=700, scrolling=False)
