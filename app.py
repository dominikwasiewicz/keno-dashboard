Ini, TOML
[theme]
base = "dark"
primaryColor = "#00aaff"
backgroundColor = "#0e1117"
secondaryBackgroundColor = "#161922"
textColor = "#e6edf3"

import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import requests
from bs4 import BeautifulSoup
import re
import datetime

st.set_page_config(page_title="Panel Analityczny Keno 1500 + Mapa i Tabela Trójek", layout="wide")

# =====================================================================
# STAŁE I FUNKCJE POMOCNICZE (CZAS, PRZERWA NOCNA 23:54 -> 06:30)
# =====================================================================
TEST_WINDOWS = [3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25]

# Teoretyczne prawdopodobieństwa losowe Keno (20 z 70)
PROB_2_2_T1 = (20 / 70) * (19 / 69) * 100.0                           # ~7.87%
PROB_3_3_T1 = (20 / 70) * (19 / 69) * (18 / 68) * 100.0               # ~2.08%
PROB_2_2_T2 = (1.0 - (1.0 - PROB_2_2_T1 / 100.0) ** 2) * 100.0        # ~15.12%
PROB_3_3_T2 = (1.0 - (1.0 - PROB_3_3_T1 / 100.0) ** 2) * 100.0        # ~4.12%

SESSION_START_MIN = 6 * 60 + 30   # 06:30 (390 min)
SESSION_END_MIN = 23 * 60 + 54    # 23:54 (1434 min)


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
        return "06:30 (następny dzień — po przerwie 23:54➔06:30)"
    if mins < SESSION_START_MIN:
        return "06:30 (start sesji dziennej)"
    next_mins = mins + 4
    if next_mins > SESSION_END_MIN:
        return "06:30 (następny dzień — po przerwie 23:54➔06:30)"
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
            if m_curr < m_prev:
                is_break = True
            elif (m_curr - m_prev) > 60:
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
    for days_back in range(0, 10):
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
        return df, f"🟢 Załadowano {len(df)} losowań Keno ({n_sessions} sesji dziennych, przerwy 23:54➔06:30 wykryte)"

    return pd.DataFrame(), "Nie udało się pobrać danych archiwalnych ze strony wynikikeno.pl."


# =====================================================================
# SILNIK ALGORYTMU (SZYBKI BACKTEST KROCZĄCY DLA OKIEN 3..25, TOP 5)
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
        "night_break_before": df["night_break_before"].tolist(),
    }


def predict_top5_at_step(t: int, window: int, strategy: str, data: dict):
    """
    Wyznacza Top 5 liczb (#1, #2, #3 do Trójki oraz #4, #5 do kolumny #4|5)
    wyłącznie z okna [t - window + 1 .. t].
    """
    start = t - window + 1
    freq_70 = data["prefix_num"][t + 1] - data["prefix_num"][start]

    if strategy == "hot":
        in_t = data["num_present"][t]
        in_t_prev = data["num_present"][t - 1] if t >= 1 else np.zeros(71, dtype=np.int16)
        nums = np.arange(1, 71)
        scores = freq_70[1:71] * 100.0 + in_t[1:71] * 10.0 + in_t_prev[1:71] * 2.0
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
        order = np.argsort(-scores, kind="mergesort")
    else:
        scores = (
            pos_hits.astype(np.float64) * 100.0
            + ball_freqs.astype(np.float64) * 10.0
            + last_trans_hit.astype(np.float64) * 3.0
        )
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
        hit_trial_indices[i] - hit_trial_indices[i - 1]
        for i in range(1, len(hit_trial_indices))
    ]
    current_gap = (total_trials - 1) - hit_trial_indices[-1]

    if gaps_between:
        avg_gap = float(np.mean(gaps_between))
        median_gap = float(np.median(gaps_between))
        min_gap = int(np.min(gaps_between))
        max_gap = int(max(int(np.max(gaps_between)), current_gap))
    else:
        avg_gap = None
        median_gap = None
        min_gap = None
        max_gap = int(max(hit_trial_indices[0], current_gap))

    return {
        "hits": len(hit_trial_indices),
        "current_gap": int(current_gap),
        "avg_gap": avg_gap,
        "median_gap": median_gap,
        "min_gap": min_gap,
        "max_gap": max_gap,
        "last_gaps": gaps_between[-10:],
    }


def run_backtest_all_windows(
    df: pd.DataFrame,
    windows: list,
    strategy: str,
    respect_night_break: bool,
    strict_session_window: bool,
):
    """
    Przeprowadza pełny backtest od początku 1500 losowań dla wszystkich zakresów W.
    Zapisuje pełny log każdej sprawdzonej gry (potrzebny do mapy kafelków i mobilnej tabeli).
    """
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
        hits_2_2_t2_idx = []
        hits_3_3_t2_idx = []
        hits_2_2_union_t2 = 0

        all_trials_log = []

        for t in range(w - 1, n - 1):
            if respect_night_break and strict_session_window:
                if sessions[t - w + 1] != sessions[t]:
                    continue

            valid_t1 = (not respect_night_break) or (sessions[t] == sessions[t + 1])
            if not valid_t1:
                continue

            top5, _ = predict_top5_at_step(t, w, strategy, data)
            p1, p2, p3, p4, p5 = top5

            # --- WERYFIKACJA T+1 ---
            set1 = sets_list[t + 1]
            h1_t1 = p1 in set1
            h2_t1 = p2 in set1
            h3_t1 = p3 in set1
            h4_t1 = p4 in set1
            h5_t1 = p5 in set1

            c2_t1 = int(h1_t1) + int(h2_t1)
            c3_t1 = c2_t1 + int(h3_t1)

            hit_2_2_t1 = (c2_t1 == 2)
            hit_3_3_t1 = (c3_t1 == 3)
            hit_2plus_t1 = (c3_t1 >= 2)

            if hit_2_2_t1:
                hits_2_2_t1_idx.append(trials_t1)
            if hit_3_3_t1:
                hits_3_3_t1_idx.append(trials_t1)

            # --- WERYFIKACJA NA 2 KOLEJNE LOSOWANIA (T+1 lub T+2) ---
            has_t2 = (t + 2 < n) and ((not respect_night_break) or (sessions[t] == sessions[t + 2]))
            hit_2_2_t2 = False
            hit_3_3_t2 = False
            hit_2plus_t2 = False
            t2_winner = None
            t2_hits_flags = (h1_t1, h2_t1, h3_t1, h4_t1, h5_t1)
            t2_c2 = c2_t1
            t2_c3 = c3_t1

            if has_t2:
                set2 = sets_list[t + 2]
                h1_s2 = p1 in set2
                h2_s2 = p2 in set2
                h3_s2 = p3 in set2
                h4_s2 = p4 in set2
                h5_s2 = p5 in set2

                c2_s2 = int(h1_s2) + int(h2_s2)
                c3_s2 = c2_s2 + int(h3_s2)

                hit_2_2_t2 = hit_2_2_t1 or (c2_s2 == 2)
                hit_3_3_t2 = hit_3_3_t1 or (c3_s2 == 3)
                hit_2plus_t2 = hit_2plus_t1 or (c3_s2 >= 2)

                # Wybór "lepszego" z losowań T+1 / T+2 do prezentacji w tabeli 2-losowaniowej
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
                if (p1 in union_12) and (p2 in union_12):
                    hits_2_2_union_t2 += 1

                if hit_2_2_t2:
                    hits_2_2_t2_idx.append(trials_t2)
                if hit_3_3_t2:
                    hits_3_3_t2_idx.append(trials_t2)

                trials_t2 += 1

            all_trials_log.append({
                "trial_idx": trials_t1,
                "session_id": int(sessions[t + 1]),
                "target_id": data["ids"][t + 1],
                "target_date": data["dates"][t + 1],
                "target_time": data["times"][t + 1],
                "src_id": data["ids"][t],
                "src_time": data["times"][t],
                "top5": top5,
                # Wynik T+1
                "flags_t1": (h1_t1, h2_t1, h3_t1, h4_t1, h5_t1),
                "c2_t1": c2_t1,
                "c3_t1": c3_t1,
                "hit_2_2_t1": hit_2_2_t1,
                "hit_3_3_t1": hit_3_3_t1,
                "hit_2plus_t1": hit_2plus_t1,
                # Wynik T+1 / T+2
                "has_t2": has_t2,
                "t2_winner": t2_winner,
                "flags_t2": t2_hits_flags,
                "c2_t2": t2_c2,
                "c3_t2": t2_c3,
                "hit_2_2_t2": hit_2_2_t2,
                "hit_3_3_t2": hit_3_3_t2,
                "hit_2plus_t2": hit_2plus_t2,
            })

            trials_t1 += 1

        next_top5, next_details = predict_top5_at_step(n - 1, w, strategy, data)

        pct_2_2_t1 = (len(hits_2_2_t1_idx) / trials_t1 * 100.0) if trials_t1 > 0 else 0.0
        pct_3_3_t1 = (len(hits_3_3_t1_idx) / trials_t1 * 100.0) if trials_t1 > 0 else 0.0
        pct_2_2_t2 = (len(hits_2_2_t2_idx) / trials_t2 * 100.0) if trials_t2 > 0 else 0.0
        pct_3_3_t2 = (len(hits_3_3_t2_idx) / trials_t2 * 100.0) if trials_t2 > 0 else 0.0
        pct_union_t2 = (hits_2_2_union_t2 / trials_t2 * 100.0) if trials_t2 > 0 else 0.0

        gap_2_2_t1 = compute_gap_stats(hits_2_2_t1_idx, trials_t1)
        gap_3_3_t1 = compute_gap_stats(hits_3_3_t1_idx, trials_t1)
        gap_2_2_t2 = compute_gap_stats(hits_2_2_t2_idx, trials_t2)
        gap_3_3_t2 = compute_gap_stats(hits_3_3_t2_idx, trials_t2)

        score_t1 = pct_2_2_t1 + 3.5 * pct_3_3_t1
        score_t2 = pct_2_2_t2 + 3.5 * pct_3_3_t2

        summary_rows.append({
            "Zakres (W)": w,
            "Próby T+1": trials_t1,
            "Traf. 2/2 (T+1)": len(hits_2_2_t1_idx),
            "% 2/2 (T+1)": round(pct_2_2_t1, 2),
            "Traf. 3/3 (T+1)": len(hits_3_3_t1_idx),
            "% 3/3 (T+1)": round(pct_3_3_t1, 2),
            "Akt. odstęp 2/2 (T+1)": gap_2_2_t1["current_gap"],
            "Śr. odstęp 2/2 (T+1)": round(gap_2_2_t1["avg_gap"], 1) if gap_2_2_t1["avg_gap"] is not None else np.nan,
            "Max odstęp 2/2 (T+1)": gap_2_2_t1["max_gap"],
            "Akt. odstęp 3/3 (T+1)": gap_3_3_t1["current_gap"],
            "Próby 2-los.": trials_t2,
            "Traf. 2/2 (T+1/T+2)": len(hits_2_2_t2_idx),
            "% 2/2 (T+1/T+2)": round(pct_2_2_t2, 2),
            "Traf. 3/3 (T+1/T+2)": len(hits_3_3_t2_idx),
            "% 3/3 (T+1/T+2)": round(pct_3_3_t2, 2),
            "% 2/2 (suma T+1∪T+2)": round(pct_union_t2, 2),
            "Akt. odstęp 2/2 (2-los.)": gap_2_2_t2["current_gap"],
            "Score T+1": round(score_t1, 2),
            "Score 2-los.": round(score_t2, 2),
            "Typ Top 2": f"{next_top5[0]:02d}, {next_top5[1]:02d}",
            "Typ Top 3": f"{next_top5[0]:02d}, {next_top5[1]:02d}, {next_top5[2]:02d}",
            "#4|5": f"{next_top5[3]:02d}|{next_top5[4]:02d}",
        })

        detailed_by_window[w] = {
            "window": w,
            "trials_t1": trials_t1,
            "trials_t2": trials_t2,
            "pct_2_2_t1": pct_2_2_t1,
            "pct_3_3_t1": pct_3_3_t1,
            "pct_2_2_t2": pct_2_2_t2,
            "pct_3_3_t2": pct_3_3_t2,
            "pct_union_t2": pct_union_t2,
            "gap_2_2_t1": gap_2_2_t1,
            "gap_3_3_t1": gap_3_3_t1,
            "gap_2_2_t2": gap_2_2_t2,
            "gap_3_3_t2": gap_3_3_t2,
            "next_top5": next_top5,
            "next_details": next_details,
            "all_trials_log": all_trials_log,
            "score_t1": score_t1,
            "score_t2": score_t2,
        }

    df_summary = pd.DataFrame(summary_rows)
    return df_summary, detailed_by_window


# =====================================================================
# KOMPONENT WIZUALNY: MAPA KAFELKÓW + MOBILNA TABELA TRÓJEK (JAK NA SCREENIE)
# =====================================================================
def render_heatmap_and_mobile_table(
    w_data: dict,
    use_t2: bool,
    track_mode: str,
    threshold_3: int,
    threshold_2: int,
    n_games: int,
    next_draw_id: int,
    next_time_short: str,
    strategy_short: str,
):
    """
    Renderuje:
    1) Pasek statystyk: Ost. N ciągłych gier (Z..): 2+/3 ... | Para #1+#2 ...
    2) Siatkę kafelków (3/3, 2/2 Para, 2/3, Odst. > próg)
    3) Kompaktową, mobilną tabelę: Los. | Trójka | Wyn. | Odst.3 / Odst.2 | #4|5
    """
    raw_log = w_data["all_trials_log"]
    if use_t2:
        filtered_log = [r for r in raw_log if r["has_t2"]]
    else:
        filtered_log = raw_log

    if not filtered_log:
        st.info("Brak wystarczającej liczby gier do wyświetlenia mapy i tabeli.")
        return

    slice_log = filtered_log[-n_games:] if len(filtered_log) > n_games else filtered_log
    total_n = len(slice_log)
    w_val = w_data["window"]

    is_pair_mode = (track_mode == "pair")
    active_thresh = threshold_2 if is_pair_mode else threshold_3
    odst_header = "Odst.2" if is_pair_mode else "Odst.3"
    orange_legend_lbl = f"Odst. 2/2 &gt;{threshold_2}" if is_pair_mode else f"Odst. 2+/3 &gt;{threshold_3}"

    # Przebieg chronologiczny po wycinku slice_log w celu policzenia dokładnych odstępów
    gap_2plus = 0
    max_gap_2plus = 0
    cnt_2plus = 0
    cnt_33 = 0

    gap_22 = 0
    max_gap_22 = 0
    cnt_22 = 0
    cnt_min12 = 0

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

        # Klasyfikacja wyniku
        if is_33:
            res_kind = "3/3"
        elif is_22:
            res_kind = "2/2"
        elif is_2plus:
            res_kind = "2/3"
        else:
            res_kind = f"{c3}/3"

        # Statystyki 2+/3
        if is_2plus:
            cnt_2plus += 1
            gap_2plus = 0
        else:
            gap_2plus += 1
            if gap_2plus > max_gap_2plus:
                max_gap_2plus = gap_2plus

        if is_33:
            cnt_33 += 1

        # Statystyki Para #1+#2
        if c2 >= 1:
            cnt_min12 += 1
        if is_22:
            cnt_22 += 1
            gap_22 = 0
        else:
            gap_22 += 1
            if gap_22 > max_gap_22:
                max_gap_22 = gap_22

        active_gap = gap_22 if is_pair_mode else gap_2plus
        active_hit = is_22 if is_pair_mode else is_2plus
        is_warn = (not active_hit) and (active_gap > active_thresh)

        enriched_rows.append({
            **item,
            "flags": flags,
            "c2": c2,
            "c3": c3,
            "res_kind": res_kind,
            "is_33": is_33,
            "is_22": is_22,
            "is_2plus": is_2plus,
            "gap_2plus": gap_2plus,
            "gap_22": gap_22,
            "active_gap": active_gap,
            "active_hit": active_hit,
            "is_warn": is_warn,
            "tag_sub": tag_sub,
        })

    pct_2plus = (cnt_2plus / total_n * 100.0) if total_n > 0 else 0.0
    pct_22 = (cnt_22 / total_n * 100.0) if total_n > 0 else 0.0
    akt_2plus = enriched_rows[-1]["gap_2plus"]
    akt_22 = enriched_rows[-1]["gap_22"]

    # Pasek podsumowania dokładnie w stylu załącznika
    horizon_tag = "2-los." if use_t2 else "T+1"
    st.markdown(
        f"<div style='font-size: 13.5px; line-height: 1.55; color: #b8c2d1; margin: 4px 0 8px 0;'>"
        f"Ost. <b style='color:#ffffff;'>{total_n}</b> ciągłych gier "
        f"(Z{w_val} {strategy_short}, {horizon_tag}): "
        f"<b style='color:#ffffff;'>2+/3: {cnt_2plus}/{total_n} ({pct_2plus:.1f}%)</b> "
        f"[<b style='color:#ffd166;'>3/3: {cnt_33}x</b>, odst. 2+/3: "
        f"<b style='color:#ffffff;'>akt. {akt_2plus}g / max {max_gap_2plus}g</b>] "
        f"| Para <span style='background:#1d2433; padding:1px 5px; border-radius:4px; "
        f"color:#e2e8f0; font-family:monospace; font-size:12px;'>#1+#2</span>: "
        f"<b style='color:#ffffff;'>2/2: {cnt_22}x ({pct_22:.1f}%)</b>, "
        f"min.1/2: <b style='color:#ffffff;'>{cnt_min12}/{total_n}</b>, "
        f"odst. 2/2: <b style='color:#ffffff;'>akt. {akt_22}g / max {max_gap_22}g</b>."
        f"</div>",
        unsafe_allow_html=True,
    )

    # --- BUDOWA SIATKI KAFELKÓW (CHRONOLOGICZNIE OD LEWEJ DO PRAWEJ) ---
    cols_per_row = 30
    tiles_html = []
    for r in enriched_rows:
        p1, p2, p3, p4, p5 = r["top5"]
        if r["is_33"]:
            t_cls = "t-gold"
        elif r["is_22"]:
            t_cls = "t-red"
        elif r["is_2plus"]:
            t_cls = "t-green"
        elif r["is_warn"]:
            t_cls = "t-orange"
        else:
            t_cls = "t-miss"

        tip = (
            f"Los. #{r['target_id']} ({r['target_time']}) | "
            f"Trójka: {p1:02d}-{p2:02d}-{p3:02d} | Wyn: {r['res_kind']} | "
            f"{odst_header}: {'TRAF' if r['active_hit'] else r['active_gap']}"
        )
        tiles_html.append(f"<div class='tile {t_cls}' title='{tip}'></div>")

    # --- BUDOWA WIERSZY MOBILNEJ TABELI (OD NAJNOWSZEGO DO NAJSTARSZEGO) ---
    next_top5 = w_data["next_top5"]
    rows_html = []

    # Przypięty pierwszy wiersz: TYP NA KOLEJNE LOSOWANIE (NIEZWERYFIKOWANY)
    rows_html.append(
        f"<tr class='row-next'>"
        f"<td class='col-los'><div class='los-id' style='color:#ffd166;'>⏭ {next_draw_id}</div>"
        f"<div class='los-tm'>{next_time_short}</div></td>"
        f"<td class='col-tri'><div class='tri-wrap'>"
        f"<span class='pill pill-next-pair'>{next_top5[0]:02d}</span>"
        f"<span class='pill pill-next-pair'>{next_top5[1]:02d}</span>"
        f"<span class='pill pill-next-3'>{next_top5[2]:02d}</span>"
        f"</div></td>"
        f"<td class='col-wyn'><span class='badge b-next'>TYP</span></td>"
        f"<td class='col-odst'><span class='odst-next'>NOWY</span></td>"
        f"<td class='col-45'><span class='n45-next'>{next_top5[3]:02d}</span>"
        f"<span class='sep'>|</span><span class='n45-next'>{next_top5[4]:02d}</span></td>"
        f"</tr>"
    )

    for idx in range(total_n - 1, -1, -1):
        r = enriched_rows[idx]
        p1, p2, p3, p4, p5 = r["top5"]
        h1, h2, h3, h4, h5 = r["flags"]

        # Styl całego wiersza + lewy kolorowy pasek
        if r["is_33"]:
            row_cls = "row-gold"
            wyn_html = f"<span class='badge b-gold'>3/3</span>"
        elif r["is_22"]:
            row_cls = "row-red"
            wyn_html = f"<span class='badge b-red'>2/2</span>"
        elif r["is_2plus"]:
            row_cls = "row-green"
            wyn_html = f"<span class='badge b-green'>2/3</span>"
        elif r["is_warn"]:
            row_cls = "row-warn"
            wyn_html = f"<span class='wyn-warn'>{r['res_kind']}</span>"
        else:
            row_cls = "row-norm"
            wyn_html = f"<span class='wyn-dim'>{r['res_kind']}</span>"

        if use_t2 and r["is_2plus"] and r["tag_sub"]:
            wyn_html += f"<div class='sub-t2'>{r['tag_sub']}</div>"

        # Pigułki Trójki: #1 i #2 trafione = zieleń ze złotą ramką, #3 trafiona = szmaragdowa
        cls_p1 = "pill-hit-pair" if h1 else "pill-miss"
        cls_p2 = "pill-hit-pair" if h2 else "pill-miss"
        cls_p3 = "pill-hit-3" if h3 else "pill-miss"

        # Kolumna Odstęp
        if r["active_hit"]:
            odst_html = "<span class='odst-traf'>TRAF</span>"
        elif r["is_warn"]:
            odst_html = f"<span class='odst-warn'>&#9888;{r['active_gap']}</span>"
        else:
            odst_html = f"<span class='odst-num'>{r['active_gap']}</span>"

        # Kolumna #4|5 z zielonym podświetleniem trafień
        c4_cls = "n45-hit" if h4 else "n45-dim"
        c5_cls = "n45-hit" if h5 else "n45-dim"

        rows_html.append(
            f"<tr class='{row_cls}'>"
            f"<td class='col-los'><div class='los-id'>{r['target_id']}</div>"
            f"<div class='los-tm'>{r['target_time']}</div></td>"
            f"<td class='col-tri'><div class='tri-wrap'>"
            f"<span class='pill {cls_p1}'>{p1:02d}</span>"
            f"<span class='pill {cls_p2}'>{p2:02d}</span>"
            f"<span class='pill {cls_p3}'>{p3:02d}</span>"
            f"</div></td>"
            f"<td class='col-wyn'>{wyn_html}</td>"
            f"<td class='col-odst'>{odst_html}</td>"
            f"<td class='col-45'><span class='{c4_cls}'>{p4:02d}</span>"
            f"<span class='sep'>|</span><span class='{c5_cls}'>{p5:02d}</span></td>"
            f"</tr>"
        )

        # Separator przerwy nocnej jeśli sesja kolejnego wiersza (starszego) jest inna
        if idx > 0 and enriched_rows[idx - 1]["session_id"] != r["session_id"]:
            prev_tm = enriched_rows[idx - 1]["target_time"]
            rows_html.append(
                f"<tr class='row-night'>"
                f"<td colspan='5'>🌙 PRZERWA NOCNA ({prev_tm} ➔ {r['target_time']})</td>"
                f"</tr>"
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
            /* --- MAPA KAFELKÓW --- */
            .heatmap-card {{
                background-color: #111622;
                border: 1px solid #242c3d;
                border-radius: 10px;
                padding: 10px 10px 12px 10px;
                margin-bottom: 10px;
            }}
            .legend {{
                display: flex;
                flex-wrap: wrap;
                gap: 10px;
                font-size: 11px;
                color: #c2cbd8;
                margin-bottom: 8px;
                align-items: center;
            }}
            .leg-item {{
                display: inline-flex;
                align-items: center;
                gap: 5px;
            }}
            .leg-box {{
                width: 9px;
                height: 9px;
                border-radius: 2px;
                display: inline-block;
            }}
            .grid {{
                display: grid;
                grid-template-columns: repeat({cols_per_row}, minmax(0, 1fr));
                gap: 3px;
            }}
            .tile {{
                height: 14px;
                border-radius: 2px;
                background-color: #1f2738;
                cursor: default;
            }}
            .t-miss {{ background-color: #1f2738; }}
            .t-gold {{ background-color: #f6c945; box-shadow: 0 0 4px rgba(246,201,69,0.55); }}
            .t-red {{ background-color: #ef4444; box-shadow: 0 0 4px rgba(239,68,68,0.55); }}
            .t-green {{ background-color: #22c55e; box-shadow: 0 0 4px rgba(34,197,94,0.45); }}
            .t-orange {{ background-color: #f59e0b; }}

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
                padding: 9px 4px;
                font-size: 12px;
                font-weight: 700;
                color: #f0b429;
                text-align: center;
            }}
            th.th-los {{ width: 22%; text-align: left; padding-left: 10px; }}
            th.th-tri {{ width: 34%; }}
            th.th-wyn {{ width: 15%; }}
            th.th-odst {{ width: 14%; }}
            th.th-45 {{ width: 15%; }}

            tbody tr {{
                border-bottom: 1px solid #1b2130;
            }}
            td {{
                padding: 7px 3px;
                text-align: center;
                vertical-align: middle;
            }}
            td.col-los {{
                text-align: left;
                padding-left: 9px;
            }}
            .los-id {{
                font-size: 12.5px;
                font-weight: 700;
                color: #f1f5f9;
                line-height: 1.15;
            }}
            .los-tm {{
                font-size: 10.5px;
                color: #7c8798;
                line-height: 1.2;
            }}

            /* Wiersze kolorowane + lewy akcent */
            tr.row-norm {{ background-color: #0f131d; }}
            tr.row-next {{
                background: linear-gradient(90deg, rgba(0,170,255,0.18) 0%, rgba(17,24,39,0.95) 100%);
                border-left: 3px solid #00aaff;
                border-bottom: 1px solid #2b456b;
            }}
            tr.row-red {{
                background: linear-gradient(90deg, rgba(185,28,28,0.38) 0%, rgba(90,20,24,0.22) 100%);
                border-left: 3px solid #ef4444;
            }}
            tr.row-green {{
                background: linear-gradient(90deg, rgba(16,120,78,0.36) 0%, rgba(16,65,50,0.20) 100%);
                border-left: 3px solid #10b981;
            }}
            tr.row-gold {{
                background: linear-gradient(90deg, rgba(217,155,15,0.38) 0%, rgba(110,80,10,0.22) 100%);
                border-left: 3px solid #f6c945;
            }}
            tr.row-warn {{
                background: linear-gradient(90deg, rgba(180,105,12,0.34) 0%, rgba(82,52,14,0.18) 100%);
                border-left: 3px solid #f59e0b;
            }}
            tr.row-night td {{
                background-color: #1c1630;
                color: #bfa3ff;
                font-size: 10.5px;
                font-weight: 600;
                padding: 4px 6px;
                letter-spacing: 0.3px;
            }}

            /* Pigułki Trójki */
            .tri-wrap {{
                display: inline-flex;
                gap: 4px;
                justify-content: center;
                align-items: center;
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
            .pill-miss {{
                background-color: #1b2232;
                border: 1px solid #2e384d;
                color: #8f9bb0;
                font-weight: 600;
            }}
            .pill-hit-pair {{
                background-color: #1f5c3a;
                border: 1.5px solid #d4b84a;
                color: #ffffff;
                box-shadow: 0 0 4px rgba(34,197,94,0.35);
            }}
            .pill-hit-3 {{
                background-color: #136f5a;
                border: 1.5px solid #34d399;
                color: #ffffff;
                box-shadow: 0 0 4px rgba(52,211,153,0.35);
            }}
            .pill-next-pair {{
                background-color: #0077b6;
                border: 1.5px solid #38bdf8;
                color: #ffffff;
            }}
            .pill-next-3 {{
                background-color: #1e293b;
                border: 1.5px dashed #ffd166;
                color: #ffd166;
            }}

            /* Kolumna Wynik */
            .badge {{
                display: inline-block;
                padding: 2px 7px;
                border-radius: 5px;
                font-size: 11px;
                font-weight: 800;
                color: #ffffff;
            }}
            .b-red {{ background-color: #ef4444; }}
            .b-green {{ background-color: #10b981; color: #052e1e; }}
            .b-gold {{ background-color: #f6c945; color: #1c1503; }}
            .b-next {{ background-color: #0284c7; color: #ffffff; font-size: 10px; }}
            .wyn-dim {{ color: #94a3b8; font-size: 12px; font-weight: 500; }}
            .wyn-warn {{ color: #f59e0b; font-size: 12px; font-weight: 700; }}
            .sub-t2 {{ font-size: 9px; color: #cbd5e1; margin-top: 1px; }}

            /* Kolumna Odstęp */
            .odst-traf {{ color: #22c55e; font-size: 11px; font-weight: 800; letter-spacing: 0.2px; }}
            .odst-warn {{ color: #fbbf24; font-size: 12px; font-weight: 800; }}
            .odst-num {{ color: #94a3b8; font-size: 12px; font-weight: 600; }}
            .odst-next {{ color: #38bdf8; font-size: 10.5px; font-weight: 700; }}

            /* Kolumna #4|5 */
            .col-45 {{
                font-size: 11.5px;
                font-variant-numeric: tabular-nums;
                white-space: nowrap;
            }}
            .n45-dim {{ color: #8c96a8; font-weight: 500; }}
            .n45-hit {{ color: #22c55e; font-weight: 800; }}
            .n45-next {{ color: #cbd5e1; font-weight: 700; }}
            .sep {{ color: #475569; margin: 0 2px; }}
        </style>
    </head>
    <body>
        <div class="heatmap-card">
            <div class="legend">
                <span class="leg-item"><span class="leg-box" style="background:#f6c945;"></span>3/3</span>
                <span class="leg-item"><span class="leg-box" style="background:#ef4444;"></span>2/2 (Para)</span>
                <span class="leg-item"><span class="leg-box" style="background:#22c55e;"></span>2/3</span>
                <span class="leg-item"><span class="leg-box" style="background:#f59e0b;"></span>{orange_legend_lbl}</span>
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
                        <th class="th-tri">Trójka</th>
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
    </body>
    </html>
    """
    # Wysokość dopasowana tak, by siatka + tabela były wygodne na telefonie i desktopie
    n_grid_rows = (total_n + cols_per_row - 1) // cols_per_row
    heatmap_height = 55 + n_grid_rows * 17
    components.html(full_html, height=heatmap_height + 685, scrolling=False)


# =====================================================================
# POBRANIE DANYCH I NAGŁÓWEK APLIKACJI
# =====================================================================
st.title("🎯 Panel Analityczny Keno 1500 — Algorytm Zakresów 2/2 i 3/3")

col_refresh, col_info_bar = st.columns([0.22, 0.78])
with col_refresh:
    if st.button("🔄 Odśwież dane (1500)", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

df, status_msg = fetch_keno_full_history(target_draws=1500)

if df.empty:
    st.error(status_msg)
    st.stop()

with col_info_bar:
    st.caption(status_msg)

last_draw = df.iloc[-1]
next_draw_id = int(last_draw["draw_id"]) + 1
next_time_label = get_next_draw_time_label(last_draw["draw_time"])
next_time_short = get_next_draw_time_short(last_draw["draw_time"])
numbers_str_last = ", ".join(f"{n:02d}" for n in last_draw["numbers_list"])

st.info(
    f"Ostatnie losowanie: **#{last_draw['draw_id']}** "
    f"({last_draw['draw_date'] + ' ' if last_draw['draw_date'] else ''}godz. **{last_draw['draw_time']}**) | "
    f"Liczby: **{numbers_str_last}**  \n"
    f"⏭️ Następne losowanie: **#{next_draw_id}** — godz. **{next_time_label}**"
)

# =====================================================================
# PANEL KONFIGURACJI ALGORYTMU
# =====================================================================
with st.expander("⚙️ Konfiguracja Algorytmu i Przerwy Nocnej (23:54 ➔ 06:30)", expanded=False):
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
        )

# Uruchomienie algorytmu dla wszystkich 12 zakresów
df_summary, detailed_by_window = run_backtest_all_windows(
    df=df,
    windows=TEST_WINDOWS,
    strategy=strategy_key,
    respect_night_break=respect_night_break,
    strict_session_window=strict_session_window,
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

df_ranked = df_summary.sort_values(
    by=[sort_col, secondary_col], ascending=[False, False]
).reset_index(drop=True)

best_w = int(df_ranked.iloc[0]["Zakres (W)"])
best_info = detailed_by_window[best_w]
best_top5 = best_info["next_top5"]
best_details = best_info["next_details"]

# Konsensus Top 3 zakresów
top3_windows = [int(x) for x in df_ranked["Zakres (W)"].head(3).tolist()]
consensus_scores = {}
for rank_i, w_cand in enumerate(top3_windows):
    weight_w = 3 - rank_i
    cand_nums = detailed_by_window[w_cand]["next_top5"][:3]
    for pos_i, num_val in enumerate(cand_nums):
        weight_pos = 3 - pos_i
        consensus_scores[num_val] = consensus_scores.get(num_val, 0) + weight_w * weight_pos

consensus_sorted = sorted(consensus_scores.items(), key=lambda x: (-x[1], x[0]))
consensus_top2 = [x[0] for x in consensus_sorted[:2]]

# =====================================================================
# SEKCJA GŁÓWNA: 2 NAJBARDZIEJ PRAWDOPODOBNE LICZBY NA KOLEJNE LOSOWANIE
# =====================================================================
st.subheader(f"🔮 Typ Algorytmu na losowanie #{next_draw_id} (godz. {next_time_short})")

pred_col1, pred_col2, pred_col3 = st.columns([1.3, 1.0, 1.2])

with pred_col1:
    st.markdown(
        f"""
        <div style="background: linear-gradient(135deg, #132238 0%, #0d1626 100%);
                    border: 2px solid #00aaff; border-radius: 12px; padding: 14px; text-align: center;">
            <div style="color: #8cc8ff; font-size: 12.5px; margin-bottom: 8px;">
                NAJLEPSZY ZAKRES: <b>Z{best_w} ({best_w} losowań)</b> • {horizon_choice}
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
                            border: 2px dashed #ffd166; color: #ffd166; font-size: 18px; font-weight: 700;
                            display: flex; align-items: center; justify-content: center; align-self: center;"
                     title="3. liczba do Trójki">
                    {best_top5[2]:02d}
                </div>
            </div>
            <div style="color: #cfd8e3; font-size: 12px;">
                <b>Para #1+#2:</b> {best_top5[0]:02d}, {best_top5[1]:02d} &nbsp;|&nbsp;
                <b>#3:</b> {best_top5[2]:02d} &nbsp;|&nbsp;
                <b>#4|5:</b> {best_top5[3]:02d}|{best_top5[4]:02d}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with pred_col2:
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
    avg_txt = f"{gap_avg_22:.1f}" if gap_avg_22 is not None else "-"
    st.metric(
        "Aktualny odstęp od trafienia 2/2",
        f"{gap_now_22} los.",
        delta=f"Śr. odstęp: {avg_txt} | Akt. 3/3: {gap_now_33}",
        delta_color="off",
    )
    st.markdown(
        f"**Konsensus Top 3 zakresów** (`Z{top3_windows[0]}`, `Z{top3_windows[1]}`, `Z{top3_windows[2]}`):  \n"
        f"Najmocniejsza para: **`{consensus_top2[0]:02d}`**, **`{consensus_top2[1]:02d}`**"
    )

# =====================================================================
# ZAKŁADKI GŁÓWNE (PIERWSZA: MAPA + MOBILNA TABELA TRÓJEK ZE SCREENA)
# =====================================================================
tab_mobile, tab_rank, tab_gaps, tab_table1500 = st.tabs([
    "🔥 1. Mapa i Tabela Trójek (Mobile)",
    "📊 2. Ranking Zakresów (3..25)",
    "⏱️ 3. Statystyki Odstępów",
    "📋 4. Tabela 1500 Losowań",
])

# ---------------------------------------------------------------------
# ZAKŁADKA 1: MAPA KAFELKÓW + TABELA TRÓJEK (DOKŁADNY STYL ZAŁĄCZNIKA)
# ---------------------------------------------------------------------
with tab_mobile:
    mc1, mc2, mc3 = st.columns([1.3, 1.0, 0.9])
    with mc1:
        track_choice = st.radio(
            "Tryb alertu i kolumny Odst.:",
            options=[
                "🟢 2+/3 (Trójka, próg >8)",
                "🔴 2/2 (Para #1+#2, próg >15)",
            ],
            index=0,
            horizontal=True,
        )
        track_mode = "pair" if track_choice.startswith("🔴") else "triple"

    with mc2:
        avail_w = df_ranked["Zakres (W)"].tolist()
        selected_w_mobile = st.selectbox(
            "Zakres do podglądu w tabeli:",
            options=avail_w,
            index=0,
            format_func=lambda x: f"Z{x} ({x} los.)" + (" ⭐ Najlepszy" if x == best_w else ""),
            key="mobile_w_sel",
        )

    with mc3:
        n_games_opt = st.selectbox(
            "Liczba gier na mapie:",
            options=[100, 200, 300, 500, 1500],
            index=2,  # domyślnie 300 jak na screenie
            format_func=lambda x: "Wszystkie (do 1500)" if x == 1500 else f"Ost. {x} gier",
        )

    with st.expander("🎚️ Progi alertu pomarańczowego (domyślnie >8 i >15)", expanded=False):
        p_col1, p_col2 = st.columns(2)
        with p_col1:
            thresh_3 = st.number_input("Próg dla 2+/3 (Trójka):", min_value=2, max_value=40, value=8, step=1)
        with p_col2:
            thresh_2 = st.number_input("Próg dla 2/2 (Para #1+#2):", min_value=3, max_value=80, value=15, step=1)

    render_heatmap_and_mobile_table(
        w_data=detailed_by_window[selected_w_mobile],
        use_t2=use_t2,
        track_mode=track_mode,
        threshold_3=int(thresh_3),
        threshold_2=int(thresh_2),
        n_games=int(n_games_opt),
        next_draw_id=next_draw_id,
        next_time_short=next_time_short,
        strategy_short=strategy_short,
    )

# ---------------------------------------------------------------------
# ZAKŁADKA 2: RANKING WSZYSTKICH 12 ZAKRESÓW (3..25)
# ---------------------------------------------------------------------
with tab_rank:
    st.subheader("Porównanie skuteczności zakresów (od początku 1500 losowań)")
    st.caption(
        f"Baza losowa Keno (20/70): "
        f"**T+1**: 2/2 = **{PROB_2_2_T1:.2f}%**, 3/3 = **{PROB_3_3_T1:.2f}%** | "
        f"**2 kolejne losowania (T+1/T+2)**: 2/2 = **{PROB_2_2_T2:.2f}%**, 3/3 = **{PROB_3_3_T2:.2f}%**."
    )

    display_cols = [
        "Zakres (W)",
        "Próby T+1",
        "Traf. 2/2 (T+1)",
        "% 2/2 (T+1)",
        "Traf. 3/3 (T+1)",
        "% 3/3 (T+1)",
        "Akt. odstęp 2/2 (T+1)",
        "Śr. odstęp 2/2 (T+1)",
        "Max odstęp 2/2 (T+1)",
        "% 2/2 (T+1/T+2)",
        "% 3/3 (T+1/T+2)",
        "% 2/2 (suma T+1∪T+2)",
        "Akt. odstęp 2/2 (2-los.)",
        "Typ Top 2",
        "Typ Top 3",
        "#4|5",
    ]
    st.dataframe(
        df_ranked[display_cols],
        hide_index=True,
        use_container_width=True,
        height=470,
    )

    ch1, ch2 = st.columns(2)
    with ch1:
        st.markdown("**Skuteczność 2/2 (%) dla zakresów 3..25**")
        st.bar_chart(df_summary.set_index("Zakres (W)")[["% 2/2 (T+1)", "% 2/2 (T+1/T+2)"]])
    with ch2:
        st.markdown("**Skuteczność 3/3 (%) dla zakresów 3..25**")
        st.bar_chart(df_summary.set_index("Zakres (W)")[["% 3/3 (T+1)", "% 3/3 (T+1/T+2)"]])

# ---------------------------------------------------------------------
# ZAKŁADKA 3: SZCZEGÓŁOWE STATYSTYKI I ODSTĘPY OD TRAFIEŃ
# ---------------------------------------------------------------------
with tab_gaps:
    st.subheader("Szczegółowa analiza odstępów między trafieniami")

    avail_w_g = df_ranked["Zakres (W)"].tolist()
    inspect_w = st.selectbox(
        "Wybierz zakres do analizy odstępów:",
        options=avail_w_g,
        index=0,
        format_func=lambda x: f"Zakres Z{x} ({x} losowań)" + (" ⭐ (Najlepszy)" if x == best_w else ""),
        key="gaps_w_sel",
    )

    w_data = detailed_by_window[inspect_w]
    g2_t1 = w_data["gap_2_2_t1"]
    g3_t1 = w_data["gap_3_3_t1"]
    g2_t2 = w_data["gap_2_2_t2"]
    g3_t2 = w_data["gap_3_3_t2"]

    def fmt_opt(val):
        return f"{val:.1f}" if isinstance(val, float) else (str(val) if val is not None else "-")

    gap_summary_df = pd.DataFrame([
        {
            "Wariant": "2/2 w T+1 (1 losowanie)",
            "Liczba trafień": g2_t1["hits"],
            "Skuteczność (%)": f"{w_data['pct_2_2_t1']:.2f}%",
            "Aktualny odstęp": g2_t1["current_gap"],
            "Średni odstęp": fmt_opt(g2_t1["avg_gap"]),
            "Mediana": fmt_opt(g2_t1["median_gap"]),
            "Min": fmt_opt(g2_t1["min_gap"]),
            "Max odstęp": g2_t1["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g2_t1["last_gaps"])) or "-",
        },
        {
            "Wariant": "3/3 w T+1 (1 losowanie)",
            "Liczba trafień": g3_t1["hits"],
            "Skuteczność (%)": f"{w_data['pct_3_3_t1']:.2f}%",
            "Aktualny odstęp": g3_t1["current_gap"],
            "Średni odstęp": fmt_opt(g3_t1["avg_gap"]),
            "Mediana": fmt_opt(g3_t1["median_gap"]),
            "Min": fmt_opt(g3_t1["min_gap"]),
            "Max odstęp": g3_t1["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g3_t1["last_gaps"])) or "-",
        },
        {
            "Wariant": "2/2 w T+1 lub T+2 (2 losowania)",
            "Liczba trafień": g2_t2["hits"],
            "Skuteczność (%)": f"{w_data['pct_2_2_t2']:.2f}%",
            "Aktualny odstęp": g2_t2["current_gap"],
            "Średni odstęp": fmt_opt(g2_t2["avg_gap"]),
            "Mediana": fmt_opt(g2_t2["median_gap"]),
            "Min": fmt_opt(g2_t2["min_gap"]),
            "Max odstęp": g2_t2["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g2_t2["last_gaps"])) or "-",
        },
        {
            "Wariant": "3/3 w T+1 lub T+2 (2 losowania)",
            "Liczba trafień": g3_t2["hits"],
            "Skuteczność (%)": f"{w_data['pct_3_3_t2']:.2f}%",
            "Aktualny odstęp": g3_t2["current_gap"],
            "Średni odstęp": fmt_opt(g3_t2["avg_gap"]),
            "Mediana": fmt_opt(g3_t2["median_gap"]),
            "Min": fmt_opt(g3_t2["min_gap"]),
            "Max odstęp": g3_t2["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g3_t2["last_gaps"])) or "-",
        },
    ])
    st.dataframe(gap_summary_df, hide_index=True, use_container_width=True)

    # Wykres odstępów między trafieniami 2/2 (T+1)
    hits_22_only = [r for r in w_data["all_trials_log"] if r["hit_2_2_t1"]]
    if len(hits_22_only) >= 2:
        df_h = pd.DataFrame([
            {"target_id": r["target_id"], "trial_idx": r["trial_idx"]}
            for r in hits_22_only
        ])
        df_h["Odstęp 2/2 (T+1)"] = df_h["trial_idx"].diff().fillna(0).astype(int)
        st.markdown(f"**Ostatnie odstępy między trafieniami 2/2 (T+1) dla Z{inspect_w}**")
        st.line_chart(df_h.tail(50).set_index("target_id")["Odstęp 2/2 (T+1)"])

# ---------------------------------------------------------------------
# ZAKŁADKA 4: PEŁNA TABELA 1500 LOSOWAŃ (Z PRZERWĄ 23:54 -> 06:30)
# ---------------------------------------------------------------------
with tab_table1500:
    st.subheader(f"📋 Pełna Tabela Losowań Keno (załadowano: {len(df)} losowań)")
    st.caption(
        "⬜ **Biały kwadrat**: powtórka w T+1 (ta sama sesja dzienna) | "
        "🔴 **Czerwone kółko**: trafienie z T-1 | "
        "🌙 **Fioletowy pasek**: przerwa nocna po 23:54 do 06:30"
    )

    tc1, tc2 = st.columns([1.4, 0.8])
    with tc1:
        view_options = sorted(list(set([v for v in [100, 300, 500, 1000, len(df)] if v <= len(df)])))
        rows_to_show = st.radio(
            "Liczba wierszy widocznych w tabeli HTML:",
            options=view_options,
            index=len(view_options) - 1,
            horizontal=True,
            format_func=lambda x: f"Wszystkie ({x})" if x == len(df) else f"Ostatnie {x}",
        )
    with tc2:
        export_cols = ["draw_id", "draw_date", "draw_time", "session_id", "night_break_before"] + [
            f"pos_{i}" for i in range(1, 21)
        ]
        csv_bytes = df[export_cols].iloc[::-1].to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label=f"⬇️ Pobierz CSV ({len(df)} losowań)",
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
                f"<td colspan='23'>🌙 PRZERWA NOCNA ({prev_row_time} ➔ {d_time}) — koniec sesji #{sess_id - 1}, start sesji #{sess_id}</td>"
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
