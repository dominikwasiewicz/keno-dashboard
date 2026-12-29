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
    page_title="Panel Analityczny Keno 1500 — Pary #1+#2 / #1+#3 / #2+#3 i Zakresy",
    layout="wide",
)

# =====================================================================
# STAŁE I FUNKCJE POMOCNICZE (CZAS, PRZERWA NOCNA 23:54 -> 06:30)
# =====================================================================
TEST_WINDOWS = [3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25]

PAIR_META = {
    "p12": {"label": "#1+#2", "idx": (0, 1), "header_dots": "●1 ●2 ○3"},
    "p13": {"label": "#1+#3", "idx": (0, 2), "header_dots": "●1 ○2 ●3"},
    "p23": {"label": "#2+#3", "idx": (1, 2), "header_dots": "○1 ●2 ●3"},
}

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

# Oczekiwana liczba pudeł (0 = trafienie po trafieniu) przy losowaniu niezależnym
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


def z_score_prop(hits: int, trials: int, base_prob_pct: float) -> float:
    if trials <= 0:
        return 0.0
    p0 = base_prob_pct / 100.0
    p_hat = hits / trials
    se = np.sqrt(p0 * (1.0 - p0) / trials)
    return float((p_hat - p0) / se) if se > 0 else 0.0


def fmt_opt(val) -> str:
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
# SILNIK ALGORYTMU (Z PRZEŁĄCZNIKIEM TIE-BREAKERA + PARY + META)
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
    tiebreak_mode: str = "legacy",
):
    """
    tiebreak_mode:
    - "legacy": klasyczny mergesort bez składnika T-2 (jak we wcześniejszej wersji)
    - "unbiased": neutralny tie-breaker bez faworyzowania niskich liczb + składnik T-2
    """
    start = t - window + 1
    freq_70 = data["prefix_num"][t + 1] - data["prefix_num"][start]
    is_unbiased = (tiebreak_mode == "unbiased")

    if strategy == "hot":
        in_t = data["num_present"][t]
        in_t_prev = data["num_present"][t - 1] if t >= 1 else np.zeros(71, dtype=np.int16)
        nums = np.arange(1, 71)
        scores = freq_70[1:71] * 100.0 + in_t[1:71] * 10.0 + in_t_prev[1:71] * 2.0
        if is_unbiased:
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

    if strategy == "pure_pos":
        scores = pos_hits.astype(np.float64)
    else:
        scores = (
            pos_hits.astype(np.float64) * 100.0
            + ball_freqs.astype(np.float64) * 10.0
            + last_trans_hit.astype(np.float64) * 3.0
        )
        if is_unbiased:
            prev2_trans_hit = data["pos_hit_next"][t - 2] if t >= 2 else np.zeros(20, dtype=np.int16)
            scores = scores + prev2_trans_hit.astype(np.float64) * 1.0

    if is_unbiased:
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
    """Liczba kolejnych pudeł między trafieniami (0 = trafienie po trafieniu)."""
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


def summarize_window_log(
    all_trials_log: list,
    window_id,
    next_top5: list,
    next_details: list,
    is_meta: bool = False,
    meta_lookback: int = None,
    next_chosen_w: int = None,
) -> dict:
    """
    Jedna wspólna funkcja agregująca wyniki T+1 i T+1/T+2 dla wszystkich 3 par
    (#1+#2, #1+#3, #2+#3), trójki 3/3 i 2+/3 — używana dla okien Z3..Z25 oraz META.
    """
    trials_t1 = len(all_trials_log)
    t2_entries = [r for r in all_trials_log if r["has_t2"]]
    trials_t2 = len(t2_entries)

    idx_t1 = {"p12": [], "p13": [], "p23": [], "h33": [], "h2p": []}
    for i, r in enumerate(all_trials_log):
        if r["hit_p12_t1"]:
            idx_t1["p12"].append(i)
        if r["hit_p13_t1"]:
            idx_t1["p13"].append(i)
        if r["hit_p23_t1"]:
            idx_t1["p23"].append(i)
        if r["hit_3_3_t1"]:
            idx_t1["h33"].append(i)
        if r["hit_2plus_t1"]:
            idx_t1["h2p"].append(i)

    idx_t2 = {"p12": [], "p13": [], "p23": [], "h33": [], "h2p": []}
    union_p12_cnt = 0
    for j, r in enumerate(t2_entries):
        if r["hit_p12_t2"]:
            idx_t2["p12"].append(j)
        if r["hit_p13_t2"]:
            idx_t2["p13"].append(j)
        if r["hit_p23_t2"]:
            idx_t2["p23"].append(j)
        if r["hit_3_3_t2"]:
            idx_t2["h33"].append(j)
        if r["hit_2plus_t2"]:
            idx_t2["h2p"].append(j)
        if r["union_2_2_t2"]:
            union_p12_cnt += 1

    pairs_stats = {}
    for pk in ("p12", "p13", "p23"):
        h_t1 = len(idx_t1[pk])
        h_t2 = len(idx_t2[pk])
        p_t1 = (h_t1 / trials_t1 * 100.0) if trials_t1 > 0 else 0.0
        p_t2 = (h_t2 / trials_t2 * 100.0) if trials_t2 > 0 else 0.0
        pairs_stats[pk] = {
            "hits_t1": h_t1,
            "pct_t1": p_t1,
            "z_t1": z_score_prop(h_t1, trials_t1, PROB_2_2_T1),
            "gap_t1": compute_gap_stats(idx_t1[pk], trials_t1),
            "hits_t2": h_t2,
            "pct_t2": p_t2,
            "z_t2": z_score_prop(h_t2, trials_t2, PROB_2_2_T2),
            "gap_t2": compute_gap_stats(idx_t2[pk], trials_t2),
        }

    best_pair_t1 = max(("p12", "p13", "p23"), key=lambda k: pairs_stats[k]["pct_t1"])
    best_pair_t2 = max(("p12", "p13", "p23"), key=lambda k: pairs_stats[k]["pct_t2"])

    pct_2_2_t1 = pairs_stats["p12"]["pct_t1"]
    pct_2_2_t2 = pairs_stats["p12"]["pct_t2"]
    pct_3_3_t1 = (len(idx_t1["h33"]) / trials_t1 * 100.0) if trials_t1 > 0 else 0.0
    pct_3_3_t2 = (len(idx_t2["h33"]) / trials_t2 * 100.0) if trials_t2 > 0 else 0.0
    pct_union_t2 = (union_p12_cnt / trials_t2 * 100.0) if trials_t2 > 0 else 0.0

    return {
        "window": window_id,
        "is_meta": is_meta,
        "meta_lookback": meta_lookback,
        "next_chosen_w": next_chosen_w,
        "trials_t1": trials_t1,
        "trials_t2": trials_t2,
        "pairs_stats": pairs_stats,
        "best_pair_t1": best_pair_t1,
        "best_pair_t2": best_pair_t2,
        "pct_2_2_t1": pct_2_2_t1,
        "pct_3_3_t1": pct_3_3_t1,
        "pct_2_2_t2": pct_2_2_t2,
        "pct_3_3_t2": pct_3_3_t2,
        "pct_union_t2": pct_union_t2,
        "gap_2_2_t1": pairs_stats["p12"]["gap_t1"],
        "gap_3_3_t1": compute_gap_stats(idx_t1["h33"], trials_t1),
        "gap_2plus_t1": compute_gap_stats(idx_t1["h2p"], trials_t1),
        "gap_2_2_t2": pairs_stats["p12"]["gap_t2"],
        "gap_3_3_t2": compute_gap_stats(idx_t2["h33"], trials_t2),
        "gap_2plus_t2": compute_gap_stats(idx_t2["h2p"], trials_t2),
        "next_top5": next_top5,
        "next_details": next_details,
        "all_trials_log": all_trials_log,
        "score_t1": pct_2_2_t1 + 3.5 * pct_3_3_t1,
        "score_t2": pct_2_2_t2 + 3.5 * pct_3_3_t2,
    }


def build_summary_row(label: str, w_info: dict, use_t2: bool, is_meta: bool = False) -> dict:
    ps = w_info["pairs_stats"]
    g2_t1 = w_info["gap_2_2_t1"]
    g3_t1 = w_info["gap_3_3_t1"]
    g2_t2 = w_info["gap_2_2_t2"]
    next_top5 = w_info["next_top5"]
    best_pk = w_info["best_pair_t2"] if use_t2 else w_info["best_pair_t1"]

    return {
        "Zakres": label,
        "Próby T+1": w_info["trials_t1"],
        "Traf. 2/2 (T+1)": g2_t1["hits"],
        "% #1+#2 (T+1)": round(ps["p12"]["pct_t1"], 2),
        "% #1+#3 (T+1)": round(ps["p13"]["pct_t1"], 2),
        "% #2+#3 (T+1)": round(ps["p23"]["pct_t1"], 2),
        "Najl. para": PAIR_META[best_pk]["label"],
        "z #1+#2": round(ps["p12"]["z_t1"], 2),
        "Traf. 3/3 (T+1)": g3_t1["hits"],
        "% 3/3 (T+1)": round(w_info["pct_3_3_t1"], 2),
        "Akt. odst. #1+#2": g2_t1["current_gap"],
        "Śr. odst. #1+#2": round(g2_t1["avg_gap"], 1) if g2_t1["avg_gap"] is not None else np.nan,
        "Max odst. #1+#2": g2_t1["max_gap"],
        "Próby 2-los.": w_info["trials_t2"],
        "% #1+#2 (2-los.)": round(ps["p12"]["pct_t2"], 2),
        "% #1+#3 (2-los.)": round(ps["p13"]["pct_t2"], 2),
        "% #2+#3 (2-los.)": round(ps["p23"]["pct_t2"], 2),
        "% 3/3 (2-los.)": round(w_info["pct_3_3_t2"], 2),
        "% suma T+1∪T+2": round(w_info["pct_union_t2"], 2),
        "Akt. odst. (2-los.)": g2_t2["current_gap"],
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
    tiebreak_mode: str,
):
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
            hit22_t1_mat[wi, s] = int(entry["hit_p12_t1"])
            hit33_t1_mat[wi, s] = int(entry["hit_3_3_t1"])
            if entry["has_t2"]:
                valid_t2_mat[wi, s] = 1
                hit22_t2_mat[wi, s] = int(entry["hit_p12_t2"])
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
            key = (sc1, sc2, -abs(w - 10))
            if best_key is None or key > best_key:
                best_key = key
                best_wi = wi

        if best_wi is None:
            continue

        cloned = dict(entry_lookup[best_wi][t])
        cloned["trial_idx"] = len(meta_log)
        cloned["chosen_w"] = avail_w[best_wi]
        meta_log.append(cloned)

    # Wybór okna na nadchodzące losowanie t = n - 1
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
        n - 1, meta_next_w, strategy, data, tiebreak_mode=tiebreak_mode
    )

    return summarize_window_log(
        all_trials_log=meta_log,
        window_id="META",
        next_top5=next_top5,
        next_details=next_details,
        is_meta=True,
        meta_lookback=meta_lookback,
        next_chosen_w=meta_next_w,
    )


def run_backtest_all_windows(
    df: pd.DataFrame,
    windows: list,
    strategy: str,
    respect_night_break: bool,
    strict_session_window: bool,
    tiebreak_mode: str,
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

        all_trials_log = []

        for t in range(w - 1, n - 1):
            if respect_night_break and strict_session_window:
                if sessions[t - w + 1] != sessions[t]:
                    continue

            valid_t1 = (not respect_night_break) or (sessions[t] == sessions[t + 1])
            if not valid_t1:
                continue

            top5, _ = predict_top5_at_step(
                t, w, strategy, data, tiebreak_mode=tiebreak_mode
            )
            p1, p2, p3, p4, p5 = top5

            # --- WERYFIKACJA T+1 ---
            set1 = sets_list[t + 1]
            h1_t1, h2_t1, h3_t1 = (p1 in set1), (p2 in set1), (p3 in set1)
            h4_t1, h5_t1 = (p4 in set1), (p5 in set1)
            f1 = (h1_t1, h2_t1, h3_t1, h4_t1, h5_t1)

            c3_t1 = int(h1_t1) + int(h2_t1) + int(h3_t1)
            hit_p12_t1 = h1_t1 and h2_t1
            hit_p13_t1 = h1_t1 and h3_t1
            hit_p23_t1 = h2_t1 and h3_t1
            hit_3_3_t1 = (c3_t1 == 3)
            hit_2plus_t1 = (c3_t1 >= 2)

            # --- WERYFIKACJA T+1 lub T+2 ---
            has_t2 = (t + 2 < n) and ((not respect_night_break) or (sessions[t] == sessions[t + 2]))
            f2 = None
            hit_p12_t2 = False
            hit_p13_t2 = False
            hit_p23_t2 = False
            hit_3_3_t2 = False
            hit_2plus_t2 = False
            union_2_2_t2 = False

            if has_t2:
                set2 = sets_list[t + 2]
                h1_s2, h2_s2, h3_s2 = (p1 in set2), (p2 in set2), (p3 in set2)
                h4_s2, h5_s2 = (p4 in set2), (p5 in set2)
                f2 = (h1_s2, h2_s2, h3_s2, h4_s2, h5_s2)

                c3_s2 = int(h1_s2) + int(h2_s2) + int(h3_s2)
                hit_p12_t2 = hit_p12_t1 or (h1_s2 and h2_s2)
                hit_p13_t2 = hit_p13_t1 or (h1_s2 and h3_s2)
                hit_p23_t2 = hit_p23_t1 or (h2_s2 and h3_s2)
                hit_3_3_t2 = hit_3_3_t1 or (c3_s2 == 3)
                hit_2plus_t2 = hit_2plus_t1 or (c3_s2 >= 2)

                union_12 = set1 | set2
                union_2_2_t2 = (p1 in union_12) and (p2 in union_12)

            all_trials_log.append({
                "src_idx": t,
                "trial_idx": len(all_trials_log),
                "session_id": int(sessions[t + 1]),
                "target_id": data["ids"][t + 1],
                "target_date": data["dates"][t + 1],
                "target_time": data["times"][t + 1],
                "src_id": data["ids"][t],
                "src_time": data["times"][t],
                "chosen_w": w,
                "top5": top5,
                "flags_t1": f1,
                "flags_s2": f2,
                "has_t2": has_t2,
                "hit_p12_t1": hit_p12_t1,
                "hit_p13_t1": hit_p13_t1,
                "hit_p23_t1": hit_p23_t1,
                "hit_3_3_t1": hit_3_3_t1,
                "hit_2plus_t1": hit_2plus_t1,
                "hit_p12_t2": hit_p12_t2,
                "hit_p13_t2": hit_p13_t2,
                "hit_p23_t2": hit_p23_t2,
                "hit_3_3_t2": hit_3_3_t2,
                "hit_2plus_t2": hit_2plus_t2,
                "union_2_2_t2": union_2_2_t2,
            })

        next_top5, next_details = predict_top5_at_step(
            n - 1, w, strategy, data, tiebreak_mode=tiebreak_mode
        )
        w_info = summarize_window_log(
            all_trials_log=all_trials_log,
            window_id=w,
            next_top5=next_top5,
            next_details=next_details,
            is_meta=False,
        )
        detailed_by_window[w] = w_info
        summary_rows.append(build_summary_row(f"Z{w}", w_info, use_t2=use_t2, is_meta=False))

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
        tiebreak_mode=tiebreak_mode,
    )

    df_summary = pd.DataFrame(summary_rows)
    return df_summary, detailed_by_window, meta_info


def get_neighbor_windows(anchor_w: int, avail_sorted_w: list, radius: int) -> list:
    if anchor_w not in avail_sorted_w:
        return avail_sorted_w[: min(len(avail_sorted_w), 2 * radius + 1)]
    idx = avail_sorted_w.index(anchor_w)
    lo = max(0, idx - radius)
    hi = min(len(avail_sorted_w), idx + radius + 1)
    return avail_sorted_w[lo:hi]


def compute_local_consensus(
    neighbor_windows: list,
    anchor_w: int,
    avail_sorted_w: list,
    detailed_by_window: dict,
):
    """
    Lokalny konsensus sąsiadów (np. Z5, Z6, [Z7], Z8, Z9) — waga rośnie wraz z bliskością
    do zakresu centralnego (anchor_w), bez mieszania odległych okien jak Z7 + Z25.
    """
    if not neighbor_windows:
        return [], []
    anchor_idx = avail_sorted_w.index(anchor_w) if anchor_w in avail_sorted_w else 0
    max_dist = max(abs(avail_sorted_w.index(w) - anchor_idx) for w in neighbor_windows)

    scores = {}
    for w in neighbor_windows:
        dist = abs(avail_sorted_w.index(w) - anchor_idx)
        w_weight = (max_dist + 1) - dist  # najbliższe okno ma największą wagę
        top3 = detailed_by_window[w]["next_top5"][:3]
        for pos_i, ball in enumerate(top3):
            scores[ball] = scores.get(ball, 0) + w_weight * (3 - pos_i)

    ranked = sorted(scores.items(), key=lambda x: (-x[1], x[0]))
    return [x[0] for x in ranked[:2]], [x[0] for x in ranked[:3]]


# =====================================================================
# KOMPONENT WIZUALNY: MAPA KAFELKÓW + MOBILNA TABELA PAR (#1+#2/#1+#3/#2+#3)
# =====================================================================
def render_heatmap_and_mobile_table(
    w_data: dict,
    use_t2: bool,
    track_mode: str,
    threshold_pair: int,
    threshold_triple: int,
    n_games: int,
    next_draw_id: int,
    next_time_short: str,
    strategy_short: str,
):
    """
    track_mode: "p12" (#1+#2), "p13" (#1+#3), "p23" (#2+#3) lub "triple" (2+/3).
    Odstęp jest liczony na pełnej historii (bez przekłamania na początku wycinka n_games).
    """
    raw_log = w_data["all_trials_log"]
    filtered_log = [r for r in raw_log if r["has_t2"]] if use_t2 else raw_log

    if not filtered_log:
        st.info("Brak wystarczającej liczby gier do wyświetlenia mapy i tabeli.")
        return

    is_meta = bool(w_data.get("is_meta", False))
    w_label = f"META ({w_data['meta_lookback']}g)" if is_meta else f"Z{w_data['window']}"

    if track_mode not in ("p12", "p13", "p23", "triple"):
        track_mode = "p12"
        
    is_triple_mode = (track_mode == "triple")
    active_thresh = threshold_triple if is_triple_mode else threshold_pair

    if is_triple_mode:
        tracked_idx = (0, 1, 2)
        tracked_label = "2+/3"
        odst_header = "Odst.3"
        tri_header = "Trójka (#1 #2 #3)"
        hit_legend_lbl = "2+/3 (Trójka)"
        yellow_legend_lbl = f"Odst. 2+/3 &gt;{threshold_triple}"
    else:
        pm = PAIR_META[track_mode]
        tracked_idx = pm["idx"]
        tracked_label = pm["label"]
        odst_header = f"Odst.{tracked_label}"
        tri_header = f"Trójka ({pm['header_dots']})"
        hit_legend_lbl = f"2/2 ({tracked_label})"
        yellow_legend_lbl = f"Odst. {tracked_label} &gt;{threshold_pair}"

    # Pełny przebieg chronologiczny po CAŁYM filtered_log -> dokładny odstęp bez artefaktu cięcia
    gap_p12 = gap_p13 = gap_p23 = gap_2plus = 0
    full_enriched = []

    for item in filtered_log:
        f1 = item["flags_t1"]
        f2 = item["flags_s2"]

        if use_t2 and f2 is not None:
            is_33 = item["hit_3_3_t2"]
            is_p12 = item["hit_p12_t2"]
            is_p13 = item["hit_p13_t2"]
            is_p23 = item["hit_p23_t2"]
            is_2plus = item["hit_2plus_t2"]

            # Wybór losowania (T+1 vs T+2), które lepiej reprezentuje aktualnie śledzony tryb
            if is_triple_mode:
                c3_1 = int(f1[0]) + int(f1[1]) + int(f1[2])
                c3_2 = int(f2[0]) + int(f2[1]) + int(f2[2])
                r1 = (int(c3_1 == 3), int(c3_1 >= 2), c3_1)
                r2 = (int(c3_2 == 3), int(c3_2 >= 2), c3_2)
            else:
                ia, ib = tracked_idx
                cp_1 = int(f1[ia]) + int(f1[ib])
                cp_2 = int(f2[ia]) + int(f2[ib])
                c3_1 = int(f1[0]) + int(f1[1]) + int(f1[2])
                c3_2 = int(f2[0]) + int(f2[1]) + int(f2[2])
                r1 = (int(c3_1 == 3), int(cp_1 == 2), cp_1, c3_1)
                r2 = (int(c3_2 == 3), int(cp_2 == 2), cp_2, c3_2)

            if r2 > r1:
                disp_flags = f2
                tag_sub = "T+2"
            else:
                disp_flags = f1
                tag_sub = "T+1"
        else:
            is_33 = item["hit_3_3_t1"]
            is_p12 = item["hit_p12_t1"]
            is_p13 = item["hit_p13_t1"]
            is_p23 = item["hit_p23_t1"]
            is_2plus = item["hit_2plus_t1"]
            disp_flags = f1
            tag_sub = ""

        gap_p12 = 0 if is_p12 else (gap_p12 + 1)
        gap_p13 = 0 if is_p13 else (gap_p13 + 1)
        gap_p23 = 0 if is_p23 else (gap_p23 + 1)
        gap_2plus = 0 if is_2plus else (gap_2plus + 1)

        if track_mode == "p12":
            active_hit, active_gap = is_p12, gap_p12
        elif track_mode == "p13":
            active_hit, active_gap = is_p13, gap_p13
        elif track_mode == "p23":
            active_hit, active_gap = is_p23, gap_p23
        else:
            active_hit, active_gap = is_2plus, gap_2plus

        c3_disp = int(disp_flags[0]) + int(disp_flags[1]) + int(disp_flags[2])
        if is_triple_mode:
            c_pair_disp = c3_disp
        else:
            c_pair_disp = int(disp_flags[tracked_idx[0]]) + int(disp_flags[tracked_idx[1]])

        is_warn = (not active_hit) and (active_gap > active_thresh)

        full_enriched.append({
            **item,
            "disp_flags": disp_flags,
            "tag_sub": tag_sub,
            "is_33": is_33,
            "is_p12": is_p12,
            "is_p13": is_p13,
            "is_p23": is_p23,
            "is_2plus": is_2plus,
            "c3_disp": c3_disp,
            "c_pair_disp": c_pair_disp,
            "active_hit": active_hit,
            "active_gap": active_gap,
            "is_warn": is_warn,
        })

    slice_rows = full_enriched[-n_games:] if len(full_enriched) > n_games else full_enriched
    total_n = len(slice_rows)

    # Statystyki na wyświetlanym wycinku
    cnt_p12 = sum(1 for r in slice_rows if r["is_p12"])
    cnt_p13 = sum(1 for r in slice_rows if r["is_p13"])
    cnt_p23 = sum(1 for r in slice_rows if r["is_p23"])
    cnt_33 = sum(1 for r in slice_rows if r["is_33"])
    cnt_2plus = sum(1 for r in slice_rows if r["is_2plus"])
    cnt_active = sum(1 for r in slice_rows if r["active_hit"])
    cnt_min1 = sum(1 for r in slice_rows if r["c_pair_disp"] >= 1)
    akt_active = slice_rows[-1]["active_gap"]
    max_active_slice = max(r["active_gap"] for r in slice_rows)
    akt_is_yellow = akt_active > active_thresh

    pct_active = cnt_active / total_n * 100.0
    pct_p12 = cnt_p12 / total_n * 100.0
    pct_p13 = cnt_p13 / total_n * 100.0
    pct_p23 = cnt_p23 / total_n * 100.0
    horizon_tag = "2-los." if use_t2 else "T+1"

    # --- SIATKA KAFELKÓW ---
    cols_per_row = 30
    tiles_html = []
    for r in slice_rows:
        p1, p2, p3, _, _ = r["top5"]
        if r["is_33"]:
            t_cls = "t-cyan"
            res_lbl = "3/3★"
        elif r["active_hit"]:
            t_cls = "t-red"
            res_lbl = f"2/2 ({tracked_label})" if not is_triple_mode else "2/3"
        elif r["is_warn"]:
            t_cls = "t-yellow"
            res_lbl = f"{r['c3_disp']}/3"
        elif (not is_triple_mode) and r["is_2plus"]:
            t_cls = "t-green"
            res_lbl = "2/3 (inna para)"
        else:
            t_cls = "t-miss"
            res_lbl = f"{r['c3_disp']}/3"

        tip = (
            f"Los. #{r['target_id']} ({r['target_time']}) | "
            f"Trójka: {p1:02d}-{p2:02d}-{p3:02d} | Wyn: {res_lbl} | "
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

    next_pills = []
    for pos_i in range(3):
        is_tr = pos_i in tracked_idx
        p_cls = "pill-next-tr" if is_tr else "pill-next-aux"
        next_pills.append(f"<span class='pill {p_cls}'>{next_top5[pos_i]:02d}</span>")

    rows_html = [
        f"<tr class='row-next'>"
        f"<td class='col-los'><div class='los-id' style='color:#7dd3fc;'>&#9654; {next_draw_id}</div>"
        f"<div class='los-tm'>{next_time_short} {next_meta_tag}</div></td>"
        f"<td class='col-tri'><div class='tri-wrap'>{''.join(next_pills)}</div></td>"
        f"<td class='col-wyn'><span class='badge b-next'>TYP</span></td>"
        f"<td class='col-odst'>{next_odst_html}</td>"
        f"<td class='col-45'><span class='n45-next'>{next_top5[3]:02d}</span>"
        f"<span class='sep'>|</span><span class='n45-next'>{next_top5[4]:02d}</span></td>"
        f"</tr>"
    ]

    for idx in range(total_n - 1, -1, -1):
        r = slice_rows[idx]
        top5 = r["top5"]
        flags = r["disp_flags"]

        # Klasa wiersza i kolumna Wyn.
        if r["is_33"]:
            row_cls = "row-cyan"
            wyn_html = "<span class='badge b-cyan'>3/3&#9733;</span>"
        elif r["active_hit"]:
            row_cls = "row-red"
            wyn_html = (
                "<span class='badge b-red'>2/3</span>"
                if is_triple_mode
                else "<span class='badge b-red'>2/2</span>"
            )
        elif r["is_warn"]:
            row_cls = "row-yellow"
            if (not is_triple_mode) and r["is_2plus"]:
                wyn_html = f"<span class='badge b-green-dim'>2/3</span><div class='sub-pair'>{r['c_pair_disp']}/2</div>"
            elif (not is_triple_mode) and r["c_pair_disp"] == 1:
                wyn_html = "<span class='wyn-part'>1/2</span>"
            else:
                wyn_html = f"<span class='wyn-yellow'>{r['c3_disp']}/3</span>"
        elif (not is_triple_mode) and r["is_2plus"]:
            row_cls = "row-green"
            wyn_html = f"<span class='badge b-green'>2/3</span><div class='sub-pair'>{r['c_pair_disp']}/2</div>"
        elif (not is_triple_mode) and r["c_pair_disp"] == 1:
            row_cls = "row-norm"
            wyn_html = "<span class='wyn-part'>1/2</span>"
        else:
            row_cls = "row-norm"
            wyn_html = f"<span class='wyn-dim'>{r['c3_disp']}/3</span>"

        if use_t2 and r["active_hit"] and r["tag_sub"]:
            wyn_html += f"<div class='sub-t2'>{r['tag_sub']}</div>"

        # 3 pigułki z wyraźnym wyróżnieniem śledzonej pary (bez przestawiania kolejności #1, #2, #3)
        pills_html = []
        for pos_i in range(3):
            is_tr = pos_i in tracked_idx
            is_hit_ball = flags[pos_i]
            if is_tr:
                if is_hit_ball and r["active_hit"]:
                    p_cls = "pill-hit-tr-full"
                elif is_hit_ball:
                    p_cls = "pill-hit-tr-part"
                else:
                    p_cls = "pill-miss-tr"
            else:
                p_cls = "pill-hit-aux" if is_hit_ball else "pill-miss-aux"
            pills_html.append(f"<span class='pill {p_cls}'>{top5[pos_i]:02d}</span>")

        # Kolumna Odst.
        if r["active_hit"]:
            odst_html = "<span class='odst-traf'>TRAF</span>"
        elif r["is_warn"]:
            odst_html = f"<span class='odst-yellow'>&#9888;{r['active_gap']}</span>"
        else:
            odst_html = f"<span class='odst-num'>{r['active_gap']}</span>"

        c4_cls = "n45-hit" if flags[3] else "n45-dim"
        c5_cls = "n45-hit" if flags[4] else "n45-dim"
        meta_chip = f" <span class='meta-chip'>Z{r['chosen_w']}</span>" if is_meta else ""

        rows_html.append(
            f"<tr class='{row_cls}'>"
            f"<td class='col-los'><div class='los-id'>{r['target_id']}</div>"
            f"<div class='los-tm'>{r['target_time']}{meta_chip}</div></td>"
            f"<td class='col-tri'><div class='tri-wrap'>{''.join(pills_html)}</div></td>"
            f"<td class='col-wyn'>{wyn_html}</td>"
            f"<td class='col-odst'>{odst_html}</td>"
            f"<td class='col-45'><span class='{c4_cls}'>{top5[3]:02d}</span>"
            f"<span class='sep'>|</span><span class='{c5_cls}'>{top5[4]:02d}</span></td>"
            f"</tr>"
        )

        if idx > 0 and slice_rows[idx - 1]["session_id"] != r["session_id"]:
            prev_tm = slice_rows[idx - 1]["target_time"]
            rows_html.append(
                f"<tr class='row-night'>"
                f"<td colspan='5'>&#127769; PRZERWA NOCNA ({prev_tm} &#10140; {r['target_time']})</td>"
                f"</tr>"
            )

    summary_html = (
        f"Ost. <b>{total_n}</b> gier ({w_label} {strategy_short}, {horizon_tag}) &bull; "
        f"Śledzone <span class='code-tag'>{tracked_label}</span>: "
        f"<b class='hl-red'>{cnt_active}/{total_n} ({pct_active:.1f}%)</b>"
        + (f", min.1/2: <b>{cnt_min1}/{total_n}</b>" if not is_triple_mode else "")
        + f", odst.: <b class='{'hl-yellow' if akt_is_yellow else ''}'>akt. {akt_active}g</b> / max <b>{max_active_slice}g</b>"
        f"<br><span class='sub-line'>Pary w wycinku: "
        f"<b>#1+#2:</b> {cnt_p12}x ({pct_p12:.1f}%) &nbsp;|&nbsp; "
        f"<b>#1+#3:</b> {cnt_p13}x ({pct_p13:.1f}%) &nbsp;|&nbsp; "
        f"<b>#2+#3:</b> {cnt_p23}x ({pct_p23:.1f}%) &nbsp;|&nbsp; "
        f"<b class='hl-cyan'>3/3: {cnt_33}x</b>, 2+/3: {cnt_2plus}x</span>"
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
            .summary-card .sub-line {{ font-size: 11.5px; color: #94a3b8; }}
            .code-tag {{
                background: #1d2536;
                border: 1px solid #303b52;
                padding: 0 5px;
                border-radius: 4px;
                font-family: monospace;
                font-size: 11.5px;
                color: #f8fafc;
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
            .t-green {{ background-color: #16a34a; opacity: 0.72; }}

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
                font-size: 11px;
                font-weight: 700;
                color: #facc15;
                text-align: center;
            }}
            th.th-los {{ width: 21%; text-align: left; padding-left: 9px; }}
            th.th-tri {{ width: 35%; }}
            th.th-wyn {{ width: 14%; }}
            th.th-odst {{ width: 16%; }}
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
                background: linear-gradient(90deg, rgba(22,101,52,0.28) 0%, rgba(14,48,32,0.15) 100%);
                border-left: 3px solid #16a34a;
            }}
            tr.row-night td {{
                background-color: #1c1630;
                color: #c4b5fd;
                font-size: 10.5px;
                font-weight: 600;
                padding: 4px 6px;
            }}

            /* Pigułki Trójki */
            .tri-wrap {{
                display: inline-flex;
                align-items: center;
                justify-content: center;
                gap: 5px;
            }}
            .pill {{
                display: inline-flex;
                align-items: center;
                justify-content: center;
                min-width: 28px;
                height: 22px;
                padding: 0 4px;
                border-radius: 5px;
                font-size: 11.5px;
                font-weight: 700;
                font-variant-numeric: tabular-nums;
            }}
            .pill-miss-tr {{
                background-color: #1e273b;
                border: 1.5px solid #475569;
                color: #cbd5e1;
                font-weight: 600;
            }}
            .pill-miss-aux {{
                background-color: #141925;
                border: 1px dashed #2b3447;
                color: #64748b;
                font-weight: 500;
            }}
            .pill-hit-tr-full {{
                background-color: #15803d;
                border: 1.5px solid #fde047;
                color: #ffffff;
                box-shadow: 0 0 6px rgba(74,222,128,0.55);
            }}
            .pill-hit-tr-part {{
                background-color: #14532d;
                border: 1.5px solid #4ade80;
                color: #dcfce7;
            }}
            .pill-hit-aux {{
                background-color: #0e7490;
                border: 1px solid #22d3ee;
                color: #ecfeff;
            }}
            .pill-next-tr {{
                background-color: #0284c7;
                border: 1.5px solid #7dd3fc;
                color: #ffffff;
            }}
            .pill-next-aux {{
                background-color: #1e293b;
                border: 1.5px dashed #64748b;
                color: #94a3b8;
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
                    <span class="leg-item"><span class="leg-box" style="background:#ef4444;"></span>{hit_legend_lbl}</span>
                    <span class="leg-item"><span class="leg-box" style="background:#22d3ee;"></span>3/3&#9733;</span>
                    <span class="leg-item"><span class="leg-box" style="background:#facc15;"></span>{yellow_legend_lbl}</span>
                    <span class="leg-item"><span class="leg-box" style="background:#16a34a; opacity:0.8;"></span>Inne 2/3</span>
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
                            <th class="th-tri">{tri_header}</th>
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
    heatmap_height = 54 + n_grid_rows * 19
    summary_height = 82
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
    st.markdown("### 🎯 Panel Analityczny Keno 1500 — Pary `#1+#2` / `#1+#3` / `#2+#3` i Sąsiedztwo")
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
# PANEL KONFIGURACJI (Z PRZEŁĄCZNIKIEM STAREGO VS NOWEGO TIE-BREAKERA)
# =====================================================================
with st.expander("⚙️ Konfiguracja Algorytmu, Tie-breakera, Przerwy Nocnej i Sąsiedztwa", expanded=False):
    c1, c2, c3 = st.columns([1.25, 1.1, 1.15])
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

        tiebreak_mode = st.radio(
            "Rozstrzyganie remisów (tie-breaker):",
            options=["legacy", "unbiased"],
            index=0,
            format_func=lambda m: (
                "Stary: klasyczny mergesort (bez składnika T-2 — jak wcześniej)"
                if m == "legacy"
                else "Nowy: neutralny hash + składnik T-2 (bez biasu niskich liczb)"
            ),
            help="Przełączaj między obiema metodami, aby bezpośrednio porównać skuteczność w rankingu.",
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

        neighbor_radius = st.selectbox(
            "Promień lokalnego konsensusu sąsiadów:",
            options=[1, 2, 3],
            index=1,
            format_func=lambda r: f"±{r} sąsiednie zakresy (np. dla Z7: "
            + ("Z6..Z8" if r == 1 else ("Z5..Z9" if r == 2 else "Z4..Z10"))
            + ")",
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
            "Okno oceny Meta-Selektora (out-of-sample):",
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
    tiebreak_mode=tiebreak_mode,
    meta_lookback=int(meta_lookback),
    use_t2=use_t2,
    optimize_goal=optimize_goal,
)

if df_summary.empty:
    st.warning("Za mało losowań do uruchomienia analizy dla wybranych zakresów.")
    st.stop()

if optimize_goal.startswith("Złożone"):
    sort_col = "Score 2-los." if use_t2 else "Score T+1"
    secondary_col = "% #1+#2 (2-los.)" if use_t2 else "% #1+#2 (T+1)"
elif optimize_goal.startswith("Maksymalna trafialność 2/2"):
    sort_col = "% #1+#2 (2-los.)" if use_t2 else "% #1+#2 (T+1)"
    secondary_col = "% 3/3 (2-los.)" if use_t2 else "% 3/3 (T+1)"
else:
    sort_col = "% 3/3 (2-los.)" if use_t2 else "% 3/3 (T+1)"
    secondary_col = "% #1+#2 (2-los.)" if use_t2 else "% #1+#2 (T+1)"

df_ranked_fixed = df_summary.sort_values(
    by=[sort_col, secondary_col], ascending=[False, False]
).reset_index(drop=True)

best_label = df_ranked_fixed.iloc[0]["Zakres"]
best_w = int(best_label[1:])
best_info = detailed_by_window[best_w]
best_top5 = best_info["next_top5"]

if meta_info is not None:
    df_meta_row = pd.DataFrame([build_summary_row("META", meta_info, use_t2=use_t2, is_meta=True)])
    df_ranked_display = pd.concat([df_ranked_fixed, df_meta_row], ignore_index=True)
else:
    df_ranked_display = df_ranked_fixed.copy()

# Lokalny konsensus sąsiadów wokół lidera (np. Z5..Z9 dla Z7 — BEZ łączenia Z7 z Z25!)
avail_sorted_w = sorted(detailed_by_window.keys())
leader_neighbors = get_neighbor_windows(best_w, avail_sorted_w, radius=int(neighbor_radius))
local_cons_top2, local_cons_top3 = compute_local_consensus(
    leader_neighbors, best_w, avail_sorted_w, detailed_by_window
)
neighbors_lbl = ", ".join(f"Z{w}" for w in leader_neighbors)

# Najlepsza para w liderze (sprawdzenie #1+#2 vs #1+#3 vs #2+#3)
best_pair_key_leader = best_info["best_pair_t2"] if use_t2 else best_info["best_pair_t1"]
best_pair_lbl_leader = PAIR_META[best_pair_key_leader]["label"]
best_pair_idx_leader = PAIR_META[best_pair_key_leader]["idx"]
best_pair_nums_leader = (best_top5[best_pair_idx_leader[0]], best_top5[best_pair_idx_leader[1]])
best_pair_pct_leader = (
    best_info["pairs_stats"][best_pair_key_leader]["pct_t2"]
    if use_t2
    else best_info["pairs_stats"][best_pair_key_leader]["pct_t1"]
)

# =====================================================================
# KARTA PREDYKCJI: 2 GŁÓWNE LICZBY + LOKALNY KONSENSUS SĄSIADÓW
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

tie_tag = "Stary mergesort" if tiebreak_mode == "legacy" else "Neutralny tie-breaker"
alert_badge_html = (
    f"<span style='background:#facc15; color:#1c1503; font-size:11px; font-weight:800; "
    f"padding:2px 8px; border-radius:999px; margin-left:6px;'>&#9888; ODST. #1+#2: {gap_now_22} (&gt;12)</span>"
    if gap_now_22 > 12
    else ""
)

pred_col1, pred_col2, pred_col3 = st.columns([1.35, 1.0, 1.25], vertical_alignment="center")

with pred_col1:
    st.markdown(
        f"""
        <div style="background: linear-gradient(135deg, #132238 0%, #0d1626 100%);
                    border: 2px solid #00aaff; border-radius: 12px; padding: 14px 16px; text-align: center;">
            <div style="color: #93c5fd; font-size: 12.5px; margin-bottom: 6px;">
                LIDER: <b>Z{best_w}</b> • {horizon_choice} • <span style="color:#cbd5e1;">{tie_tag}</span> {alert_badge_html}
            </div>
            <div style="display: flex; justify-content: center; gap: 14px; margin: 10px 0;">
                <div style="width: 60px; height: 60px; border-radius: 50%; background: #00aaff;
                            color: #0b101b; font-size: 25px; font-weight: 800;
                            display: flex; align-items: center; justify-content: center;
                            box-shadow: 0 0 12px rgba(0,170,255,0.65);">
                    {best_top5[0]:02d}
                </div>
                <div style="width: 60px; height: 60px; border-radius: 50%; background: #00aaff;
                            color: #0b101b; font-size: 25px; font-weight: 800;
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
            <div style="color: #e2e8f0; font-size: 13px; margin-top: 4px;">
                <b>#1+#2:</b> <span style="color:#7dd3fc;">{best_top5[0]:02d}, {best_top5[1]:02d}</span>
                &nbsp;|&nbsp; <b>#3:</b> {best_top5[2]:02d}
                &nbsp;|&nbsp; <b>#4|5:</b> {best_top5[3]:02d}|{best_top5[4]:02d}
            </div>
            <div style="color: #94a3b8; font-size: 11.5px; margin-top: 3px;">
                Najlepsza para w Z{best_w} (1500 los.): <b style="color:#facc15;">{best_pair_lbl_leader}</b>
                ({best_pair_nums_leader[0]:02d}, {best_pair_nums_leader[1]:02d} — <b>{best_pair_pct_leader:.2f}%</b>)
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with pred_col2:
    st.metric(
        f"Trafialność #1+#2 (Z{best_w})",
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
        "Aktualny odstęp #1+#2 (pudła)",
        f"{gap_now_22} los.",
        delta=f"Śr.: {fmt_opt(gap_avg_22)} | Akt. 3/3: {gap_now_33}",
        delta_color="off",
    )
    meta_txt = (
        f"  \n**META ({meta_lookback}g, out-of-sample):** `Z{meta_info['next_chosen_w']}` → "
        f"**`{meta_info['next_top5'][0]:02d}, {meta_info['next_top5'][1]:02d}`** "
        f"(`{meta_info['pct_2_2_t2' if use_t2 else 'pct_2_2_t1']:.2f}%`)"
        if meta_info is not None
        else ""
    )
    st.markdown(
        f"**Lokalny konsensus sąsiadów** (`{neighbors_lbl}`):  \n"
        f"Para: **`{local_cons_top2[0]:02d}`**, **`{local_cons_top2[1]:02d}`** "
        f"(Trójka: `{', '.join(f'{x:02d}' for x in local_cons_top3)}`)"
        + meta_txt
    )

# =====================================================================
# ZAKŁADKI GŁÓWNE
# =====================================================================
tab_mobile, tab_rank, tab_gaps, tab_table1500 = st.tabs([
    "🔥 1. Mapa i Tabela Par (Mobile)",
    "📊 2. Sąsiedztwo, Ranking i Pary",
    "⏱️ 3. Statystyki Odstępów",
    "📋 4. Tabela 1500 Losowań",
])

# ---------------------------------------------------------------------
# ZAKŁADKA 1: MAPA KAFELKÓW + TABELA WYBRANEJ PARY (#1+#2 / #1+#3 / #2+#3)
# ---------------------------------------------------------------------
with tab_mobile:
    mc_p1, mc_p2, mc_p3, mc_p4 = st.columns([0.75, 0.75, 1.05, 0.85])
    with mc_p1:
        thresh_pair = int(
            st.number_input(
                "Żółty alert pary 2/2 (>):",
                min_value=3,
                max_value=80,
                value=12,
                step=1,
            )
        )
    with mc_p2:
        thresh_triple = int(
            st.number_input(
                "Żółty alert 2+/3 (>):",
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
            return f"Z{opt} ({opt} los.)" + (" ⭐ Lider" if opt == best_w else "")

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

    target_w_data = meta_info if selected_w_mobile == "META" else detailed_by_window[selected_w_mobile]
    ps_sel = target_w_data["pairs_stats"]
    best_pk_sel = target_w_data["best_pair_t2"] if use_t2 else target_w_data["best_pair_t1"]
    top5_sel = target_w_data["next_top5"]

    # Kompaktowe porównanie 3 par na PEŁNYCH 1500 losowaniach dla wybranego zakresu
    pcols = st.columns(3)
    for col_box, pk in zip(pcols, ("p12", "p13", "p23")):
        st_p = ps_sel[pk]
        pct_v = st_p["pct_t2"] if use_t2 else st_p["pct_t1"]
        hits_v = st_p["hits_t2"] if use_t2 else st_p["hits_t1"]
        gap_d = st_p["gap_t2"] if use_t2 else st_p["gap_t1"]
        ia, ib = PAIR_META[pk]["idx"]
        trophy = " 🏆" if pk == best_pk_sel else ""
        base_ref = PROB_2_2_T2 if use_t2 else PROB_2_2_T1
        with col_box:
            st.metric(
                f"Para {PAIR_META[pk]['label']}{trophy} (typ: {top5_sel[ia]:02d}, {top5_sel[ib]:02d})",
                f"{pct_v:.2f}% ({hits_v}x)",
                delta=f"Akt. odst.: {gap_d['current_gap']} | Max: {gap_d['max_gap']} ({pct_v - base_ref:+.2f} pp)",
                delta_color="off",
            )

    track_mode = st.radio(
        "Wybierz parę / zestaw do śledzenia i liczenia odstępu do żółtego alertu:",
        options=["p12", "p13", "p23", "triple"],
        index=0,
        horizontal=True,
        format_func=lambda m: (
            f"🔴 Para #1+#2 (żółty >{thresh_pair})"
            if m == "p12"
            else (
                f"🟠 Para #1+#3 (żółty >{thresh_pair})"
                if m == "p13"
                else (
                    f"🟣 Para #2+#3 (żółty >{thresh_pair})"
                    if m == "p23"
                    else f"🟢 Trójka 2+/3 (żółty >{thresh_triple})"
                )
            )
        ),
        key="mobile_track_mode",
    )

    render_heatmap_and_mobile_table(
        w_data=target_w_data,
        use_t2=use_t2,
        track_mode=track_mode,
        threshold_pair=thresh_pair,
        threshold_triple=thresh_triple,
        n_games=int(n_games_opt),
        next_draw_id=next_draw_id,
        next_time_short=next_time_short,
        strategy_short=strategy_short,
    )

# ---------------------------------------------------------------------
# ZAKŁADKA 2: SĄSIEDZTWO LIDERA + RANKING + PORÓWNANIE PAR #1+#2/#1+#3/#2+#3
# ---------------------------------------------------------------------
with tab_rank:
    # --- SEKCJA A: PANEL SĄSIEDZTWA (np. Z4, Z5, Z6, [Z7], Z8, Z9) ---
    st.subheader("🧭 1. Panel Sąsiedztwa Zakresów (zamiast mieszania odległych okien)")
    nb_c1, nb_c2 = st.columns([1.0, 1.0])
    with nb_c1:
        anchor_w_ui = st.selectbox(
            "Zakres środkowy (domyślnie lider):",
            options=avail_sorted_w,
            index=avail_sorted_w.index(best_w),
            format_func=lambda w: f"Z{w} ({w} losowań)" + (" ⭐ Lider" if w == best_w else ""),
            key="nb_anchor_sel",
        )
    with nb_c2:
        nb_rad_ui = st.radio(
            "Szerokość sąsiedztwa:",
            options=[1, 2, 3],
            index=min(int(neighbor_radius) - 1, 2),
            horizontal=True,
            format_func=lambda r: f"±{r} ({2*r+1} sąsiednich okien)",
            key="nb_radius_sel",
        )

    nb_windows = get_neighbor_windows(anchor_w_ui, avail_sorted_w, radius=int(nb_rad_ui))
    nb_cons2, nb_cons3 = compute_local_consensus(nb_windows, anchor_w_ui, avail_sorted_w, detailed_by_window)

    nb_rows = []
    for w in nb_windows:
        wi = detailed_by_window[w]
        ps = wi["pairs_stats"]
        t5 = wi["next_top5"]
        p12_v = ps["p12"]["pct_t2"] if use_t2 else ps["p12"]["pct_t1"]
        p13_v = ps["p13"]["pct_t2"] if use_t2 else ps["p13"]["pct_t1"]
        p23_v = ps["p23"]["pct_t2"] if use_t2 else ps["p23"]["pct_t1"]
        p33_v = wi["pct_3_3_t2"] if use_t2 else wi["pct_3_3_t1"]
        odst_v = ps["p12"]["gap_t2"]["current_gap"] if use_t2 else ps["p12"]["gap_t1"]["current_gap"]
        best_pk = wi["best_pair_t2"] if use_t2 else wi["best_pair_t1"]
        nb_rows.append({
            "Zakres": f"▶ Z{w}" if w == anchor_w_ui else f"Z{w}",
            "Próby": wi["trials_t2"] if use_t2 else wi["trials_t1"],
            "% #1+#2": round(p12_v, 2),
            "% #1+#3": round(p13_v, 2),
            "% #2+#3": round(p23_v, 2),
            "% 3/3": round(p33_v, 2),
            "Najl. para": PAIR_META[best_pk]["label"],
            "Akt. odst. #1+#2": odst_v,
            "Trójka (#1, #2, #3)": f"{t5[0]:02d}, {t5[1]:02d}, {t5[2]:02d}",
        })

    df_nb = pd.DataFrame(nb_rows)
    st.caption(
        f"Sąsiedztwo **`{', '.join(f'Z{w}' for w in nb_windows)}`** → "
        f"Lokalny konsensus: para **`{nb_cons2[0]:02d}, {nb_cons2[1]:02d}`** "
        f"(trójka: `{', '.join(f'{x:02d}' for x in nb_cons3)}`). "
        f"Sprawdź, czy wokół `Z{anchor_w_ui}` tworzy się stabilna górka, czy pojedynczy wyskok."
    )
    st.dataframe(
        df_nb,
        hide_index=True,
        use_container_width=True,
        column_config={
            "% #1+#2": st.column_config.NumberColumn("% #1+#2", format="%.2f%%"),
            "% #1+#3": st.column_config.NumberColumn("% #1+#3", format="%.2f%%"),
            "% #2+#3": st.column_config.NumberColumn("% #2+#3", format="%.2f%%"),
            "% 3/3": st.column_config.NumberColumn("% 3/3", format="%.2f%%"),
        },
    )

    st.divider()

    # --- SEKCJA B: PORÓWNANIE PAR #1+#2 vs #1+#3 vs #2+#3 NA 1500 LOSOWANIACH ---
    st.subheader("🎯 2. Która para z Trójki trafia częściej? (`#1+#2` vs `#1+#3` vs `#2+#3`)")

    tot_trials = sum(detailed_by_window[w]["trials_t2" if use_t2 else "trials_t1"] for w in avail_sorted_w)
    tot_p12 = sum(detailed_by_window[w]["pairs_stats"]["p12"]["hits_t2" if use_t2 else "hits_t1"] for w in avail_sorted_w)
    tot_p13 = sum(detailed_by_window[w]["pairs_stats"]["p13"]["hits_t2" if use_t2 else "hits_t1"] for w in avail_sorted_w)
    tot_p23 = sum(detailed_by_window[w]["pairs_stats"]["p23"]["hits_t2" if use_t2 else "hits_t1"] for w in avail_sorted_w)
    base_pair_pct = PROB_2_2_T2 if use_t2 else PROB_2_2_T1

    agg_c1, agg_c2, agg_c3 = st.columns(3)
    for box, lbl, hits_tot in [
        (agg_c1, "Łącznie wszystkie 12 zakresów: #1+#2", tot_p12),
        (agg_c2, "Łącznie wszystkie 12 zakresów: #1+#3", tot_p13),
        (agg_c3, "Łącznie wszystkie 12 zakresów: #2+#3", tot_p23),
    ]:
        pct_tot = (hits_tot / tot_trials * 100.0) if tot_trials > 0 else 0.0
        with box:
            st.metric(
                lbl,
                f"{pct_tot:.2f}% ({hits_tot} / {tot_trials})",
                delta=f"{pct_tot - base_pair_pct:+.2f} pp vs losowe ({base_pair_pct:.2f}%)",
            )

    chart_order = [f"Z{w}" for w in avail_sorted_w]
    pair_chart_rows = []
    for w in avail_sorted_w:
        ps = detailed_by_window[w]["pairs_stats"]
        for pk in ("p12", "p13", "p23"):
            pair_chart_rows.append({
                "Zakres": f"Z{w}",
                "Para": PAIR_META[pk]["label"],
                "Procent": round(ps[pk]["pct_t2" if use_t2 else "pct_t1"], 2),
            })
    if meta_info is not None:
        chart_order_with_meta = chart_order + ["META"]
        for pk in ("p12", "p13", "p23"):
            pair_chart_rows.append({
                "Zakres": "META",
                "Para": PAIR_META[pk]["label"],
                "Procent": round(meta_info["pairs_stats"][pk]["pct_t2" if use_t2 else "pct_t1"], 2),
            })
    else:
        chart_order_with_meta = chart_order

    df_pair_chart = pd.DataFrame(pair_chart_rows)
    pair_bars = (
        alt.Chart(df_pair_chart)
        .mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2)
        .encode(
            x=alt.X("Zakres:N", sort=chart_order_with_meta, title="Zakres"),
            xOffset=alt.XOffset("Para:N", sort=["#1+#2", "#1+#3", "#2+#3"]),
            y=alt.Y("Procent:Q", title=f"Skuteczność 2/2 (%) — {'2-los.' if use_t2 else 'T+1'}"),
            color=alt.Color(
                "Para:N",
                scale=alt.Scale(
                    domain=["#1+#2", "#1+#3", "#2+#3"],
                    range=["#ef4444", "#f97316", "#a855f7"],
                ),
                legend=alt.Legend(orient="top", title=None),
            ),
            tooltip=["Zakres:N", "Para:N", alt.Tooltip("Procent:Q", format=".2f")],
        )
    )
    pair_rule = (
        alt.Chart(pd.DataFrame({"y": [base_pair_pct], "Opis": [f"Baza losowa ({base_pair_pct:.2f}%)"]}))
        .mark_rule(strokeDash=[5, 4], color="#facc15", strokeWidth=1.5)
        .encode(y="y:Q", tooltip=["Opis:N"])
    )
    st.altair_chart((pair_bars + pair_rule).properties(height=280), use_container_width=True)

    st.divider()

    # --- SEKCJA C: PEŁNY RANKING 12 ZAKRESÓW + META ---
    st.subheader("📊 3. Pełny Ranking Zakresów (3..25 + META out-of-sample)")
    st.caption(
        f"Baza losowa Keno (20/70): **T+1**: 2/2 = **{PROB_2_2_T1:.2f}%**, 3/3 = **{PROB_3_3_T1:.2f}%** | "
        f"**2-los. (T+1/T+2)**: 2/2 = **{PROB_2_2_T2:.2f}%**, 3/3 = **{PROB_3_3_T2:.2f}%** | "
        f"**suma T+1∪T+2**: ~**{PROB_UNION_2_2_T2:.2f}%**. "
        f"Aktywny tie-breaker: **{tie_tag}**."
    )

    display_cols = [
        "Zakres",
        "Próby T+1",
        "% #1+#2 (T+1)",
        "% #1+#3 (T+1)",
        "% #2+#3 (T+1)",
        "Najl. para",
        "z #1+#2",
        "% 3/3 (T+1)",
        "Akt. odst. #1+#2",
        "Śr. odst. #1+#2",
        "Max odst. #1+#2",
        "% #1+#2 (2-los.)",
        "% 3/3 (2-los.)",
        "% suma T+1∪T+2",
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

    st.dataframe(
        df_ranked_display[display_cols].style.apply(style_ranking_rows, axis=1),
        hide_index=True,
        use_container_width=True,
        height=495,
        column_config={
            "Zakres": st.column_config.TextColumn("Zakres", width="small"),
            "Próby T+1": st.column_config.NumberColumn("Próby", format="%d", width="small"),
            "% #1+#2 (T+1)": st.column_config.NumberColumn("#1+#2 T+1", format="%.2f%%", width="small"),
            "% #1+#3 (T+1)": st.column_config.NumberColumn("#1+#3 T+1", format="%.2f%%", width="small"),
            "% #2+#3 (T+1)": st.column_config.NumberColumn("#2+#3 T+1", format="%.2f%%", width="small"),
            "Najl. para": st.column_config.TextColumn("Najl. para", width="small"),
            "z #1+#2": st.column_config.NumberColumn("z-score", format="%+.2f", width="small"),
            "% 3/3 (T+1)": st.column_config.NumberColumn("3/3 T+1", format="%.2f%%", width="small"),
            "Akt. odst. #1+#2": st.column_config.NumberColumn("Akt.", format="%d", width="small"),
            "Śr. odst. #1+#2": st.column_config.NumberColumn("Śr.", format="%.1f", width="small"),
            "Max odst. #1+#2": st.column_config.NumberColumn("Max", format="%d", width="small"),
            "% #1+#2 (2-los.)": st.column_config.NumberColumn("#1+#2 2-los.", format="%.2f%%", width="small"),
            "% 3/3 (2-los.)": st.column_config.NumberColumn("3/3 2-los.", format="%.2f%%", width="small"),
            "% suma T+1∪T+2": st.column_config.NumberColumn("T+1∪T+2", format="%.2f%%", width="small"),
            "Dwójka #1+#2": st.column_config.TextColumn("#1+#2", width="small"),
            "#3": st.column_config.TextColumn("#3", width="small"),
            "#4|5": st.column_config.TextColumn("#4|5", width="small"),
        },
    )

    # Wykresy zgrupowane Altair: T+1 vs T+1/T+2
    chart_base = df_summary.copy()
    if meta_info is not None:
        chart_base = pd.concat(
            [chart_base, pd.DataFrame([build_summary_row("META", meta_info, use_t2=use_t2, is_meta=True)])],
            ignore_index=True,
        )

    def build_grouped_altair_chart(df_src, col_t1, col_t2, title_y, base_t1, base_t2):
        melted = df_src.melt(
            id_vars=["Zakres"],
            value_vars=[col_t1, col_t2],
            var_name="Horyzont",
            value_name="Procent",
        )
        melted["Horyzont"] = melted["Horyzont"].map({col_t1: "T+1 (1 los.)", col_t2: "T+1/T+2 (2 los.)"})

        bars = (
            alt.Chart(melted)
            .mark_bar(cornerRadiusTopLeft=2, cornerRadiusTopRight=2)
            .encode(
                x=alt.X("Zakres:N", sort=chart_order_with_meta, title="Zakres"),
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
            {"val": base_t1, "Opis": f"Losowe T+1 ({base_t1:.2f}%)"},
            {"val": base_t2, "Opis": f"Losowe 2-los. ({base_t2:.2f}%)"},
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
        return (bars + rules).properties(height=280)

    ch1, ch2 = st.columns(2)
    with ch1:
        st.markdown("**Skuteczność #1+#2 (%) — T+1 vs T+1/T+2**")
        st.altair_chart(
            build_grouped_altair_chart(
                chart_base, "% #1+#2 (T+1)", "% #1+#2 (2-los.)", "Trafialność #1+#2 (%)", PROB_2_2_T1, PROB_2_2_T2
            ),
            use_container_width=True,
        )
    with ch2:
        st.markdown("**Skuteczność 3/3 (%) — T+1 vs T+1/T+2**")
        st.altair_chart(
            build_grouped_altair_chart(
                chart_base, "% 3/3 (T+1)", "% 3/3 (2-los.)", "Trafialność 3/3 (%)", PROB_3_3_T1, PROB_3_3_T2
            ),
            use_container_width=True,
        )

# ---------------------------------------------------------------------
# ZAKŁADKA 3: STATYSTYKI ODSTĘPÓW (WSZYSTKIE 3 PARY + 3/3 + WYKRES)
# ---------------------------------------------------------------------
with tab_gaps:
    st.subheader("Szczegółowa analiza odstępów między trafieniami")
    st.caption(
        "Wszystkie wartości oznaczają **liczbę kolejnych pudeł** po ostatnim trafieniu (`0` = dwa trafienia pod rząd)."
    )

    gc1, gc2 = st.columns([1.2, 1.0])
    with gc1:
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
                else f"Zakres Z{x} ({x} losowań)" + (" ⭐ Lider" if x == best_w else "")
            ),
            key="gaps_w_sel",
        )
    with gc2:
        chart_pair_key = st.radio(
            "Para na wykresie odstępów (T+1):",
            options=["p12", "p13", "p23"],
            index=0,
            horizontal=True,
            format_func=lambda k: f"Para {PAIR_META[k]['label']}",
            key="gaps_pair_sel",
        )

    w_data = meta_info if inspect_w == "META" else detailed_by_window[inspect_w]
    ps_g = w_data["pairs_stats"]
    g3_t1 = w_data["gap_3_3_t1"]
    gp_t1 = w_data["gap_2plus_t1"]
    g3_t2 = w_data["gap_3_3_t2"]

    def make_gap_row(name, g_obj, pct_val, exp_miss):
        return {
            "Wariant": name,
            "Trafienia": g_obj["hits"],
            "Skuteczność": f"{pct_val:.2f}%",
            "Akt. odst.": g_obj["current_gap"],
            "Śr. odst.": fmt_opt(g_obj["avg_gap"]),
            "Losowa": f"{exp_miss:.1f}",
            "Mediana": fmt_opt(g_obj["median_gap"]),
            "Min": fmt_opt(g_obj["min_gap"]),
            "Max": g_obj["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g_obj["last_gaps"])) or "-",
        }

    gap_rows = [
        make_gap_row("Para #1+#2 (T+1)", ps_g["p12"]["gap_t1"], ps_g["p12"]["pct_t1"], EXP_MISS_2_2_T1),
        make_gap_row("Para #1+#3 (T+1)", ps_g["p13"]["gap_t1"], ps_g["p13"]["pct_t1"], EXP_MISS_2_2_T1),
        make_gap_row("Para #2+#3 (T+1)", ps_g["p23"]["gap_t1"], ps_g["p23"]["pct_t1"], EXP_MISS_2_2_T1),
        make_gap_row("Trójka 3/3 (T+1)", g3_t1, w_data["pct_3_3_t1"], EXP_MISS_3_3_T1),
        make_gap_row(
            "Trójka 2+/3 (T+1)",
            gp_t1,
            (gp_t1["hits"] / w_data["trials_t1"] * 100.0) if w_data["trials_t1"] else 0.0,
            EXP_MISS_2PLUS_T1,
        ),
        make_gap_row("Para #1+#2 (T+1/T+2)", ps_g["p12"]["gap_t2"], ps_g["p12"]["pct_t2"], EXP_MISS_2_2_T2),
        make_gap_row("Para #1+#3 (T+1/T+2)", ps_g["p13"]["gap_t2"], ps_g["p13"]["pct_t2"], EXP_MISS_2_2_T2),
        make_gap_row("Para #2+#3 (T+1/T+2)", ps_g["p23"]["gap_t2"], ps_g["p23"]["pct_t2"], EXP_MISS_2_2_T2),
        make_gap_row("Trójka 3/3 (T+1/T+2)", g3_t2, w_data["pct_3_3_t2"], EXP_MISS_3_3_T2),
    ]

    st.dataframe(
        pd.DataFrame(gap_rows),
        hide_index=True,
        use_container_width=True,
        column_config={
            "Wariant": st.column_config.TextColumn("Wariant", width="medium"),
            "Trafienia": st.column_config.NumberColumn("Traf.", format="%d", width="small"),
            "Skuteczność": st.column_config.TextColumn("Skut.", width="small"),
            "Akt. odst.": st.column_config.NumberColumn("Akt.", format="%d", width="small"),
            "Śr. odst.": st.column_config.TextColumn("Śr.", width="small"),
            "Losowa": st.column_config.TextColumn("Losowa", width="small"),
            "Mediana": st.column_config.TextColumn("Med.", width="small"),
            "Min": st.column_config.TextColumn("Min", width="small"),
            "Max": st.column_config.NumberColumn("Max", format="%d", width="small"),
            "Ostatnie 10 odstępów": st.column_config.TextColumn("Ostatnie 10 odstępów", width="medium"),
        },
    )

    hit_flag_col = f"hit_{chart_pair_key}_t1"
    hits_sel = [r for r in w_data["all_trials_log"] if r[hit_flag_col]]
    if len(hits_sel) >= 2:
        df_h = pd.DataFrame([
            {"target_id": str(r["target_id"]), "trial_idx": r["trial_idx"]}
            for r in hits_sel
        ])
        df_h["Odstęp"] = df_h["trial_idx"].diff() - 1
        df_h = df_h.dropna(subset=["Odstęp"]).tail(50).reset_index(drop=True)
        df_h["Odstęp"] = df_h["Odstęp"].astype(int)

        w_lbl = "META" if inspect_w == "META" else f"Z{inspect_w}"
        st.markdown(
            f"**Ostatnie odstępy (liczba pudeł) między trafieniami pary {PAIR_META[chart_pair_key]['label']} (T+1) — {w_lbl}**"
        )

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
                    title=f"Losowanie trafienia {PAIR_META[chart_pair_key]['label']}",
                    axis=alt.Axis(values=tick_vals, labelAngle=-35),
                ),
                y=alt.Y("Odstęp:Q", title="Liczba pudeł przed trafieniem"),
                tooltip=["target_id:N", "Odstęp:Q"],
            )
        )
        alert_rule = (
            alt.Chart(pd.DataFrame({"y": [thresh_pair], "Opis": [f"Żółty alert (>{thresh_pair})"]}))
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
# ZAKŁADKA 4: PEŁNA TABELA 1500 LOSOWAŃ (DOMYŚLNIE 300 DLA TELEFONU)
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
