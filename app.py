import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import altair as alt
import requests
from bs4 import BeautifulSoup
from collections import defaultdict
from itertools import combinations
import re
import datetime

try:
    from zoneinfo import ZoneInfo
    WARSAW_TZ = ZoneInfo("Europe/Warsaw")
except Exception:
    WARSAW_TZ = datetime.timezone(datetime.timedelta(hours=1))

st.set_page_config(
    page_title="Keno V22 — Uczciwy Test OOS 1500 + Super-Selektor",
    layout="wide",
)

# =====================================================================
# STAŁE, PRAWDOPODOBIEŃSTWA I TABELA WYGRANYCH KENO PL
# =====================================================================
V22_WINDOWS = [5, 6, 7, 8, 9, 10, 12, 15]
ALL_PAIR_COMBOS = list(combinations(range(5), 2))  # 10 par z TOP 5

KENO_PAYOUT_MULT_2 = {2: 7.0}                 # 2/2 -> 14 zł przy stawce 2 zł
KENO_PAYOUT_MULT_3 = {2: 2.0, 3: 9.0}         # 2/3 -> 4 zł, 3/3 -> 18 zł

# Teoretyczne prawdopodobieństwa losowe Keno (20 z 70)
PROB_2_2_T1 = (20 / 70) * (19 / 69) * 100.0                            # 7.87%
PROB_MIN1_2_T1 = (1.0 - (50 / 70) * (49 / 69)) * 100.0                 # 49.28%
PROB_3_3_T1 = (20 / 70) * (19 / 69) * (18 / 68) * 100.0                # 2.08%
PROB_2_2_IN_10 = (1.0 - (1.0 - PROB_2_2_T1 / 100.0) ** 10) * 100.0     # 55.94%
EXP_MISS_2_2 = (100.0 - PROB_2_2_T1) / PROB_2_2_T1                     # 11.7 pudeł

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


def compute_next_draw_datetime(last_date_str: str, last_time_str: str):
    """Wyznacza czas kolejnego losowania w strefie Europe/Warsaw z przerwą 23:54 -> 06:30."""
    now_pl = datetime.datetime.now(WARSAW_TZ)
    mins = parse_time_to_minutes(last_time_str)
    if mins is None:
        return None, "--:--", False

    base_date = now_pl.date()
    if isinstance(last_date_str, str) and re.match(r"^\d{2}-\d{2}-\d{4}$", last_date_str.strip()):
        try:
            base_date = datetime.datetime.strptime(last_date_str.strip(), "%d-%m-%Y").date()
        except Exception:
            base_date = now_pl.date()
    else:
        if now_pl.hour < 5 and mins >= 22 * 60:
            base_date = (now_pl - datetime.timedelta(days=1)).date()

    h, m = divmod(mins, 60)
    last_dt = datetime.datetime(base_date.year, base_date.month, base_date.day, h, m, tzinfo=WARSAW_TZ)

    if mins >= SESSION_END_MIN:
        next_day = base_date + datetime.timedelta(days=1)
        next_dt = datetime.datetime(next_day.year, next_day.month, next_day.day, 6, 30, tzinfo=WARSAW_TZ)
        return next_dt, "06:30 (po przerwie 23:54➔06:30)", True
    if mins < SESSION_START_MIN:
        next_dt = datetime.datetime(base_date.year, base_date.month, base_date.day, 6, 30, tzinfo=WARSAW_TZ)
        return next_dt, "06:30 (start sesji)", False

    next_dt = last_dt + datetime.timedelta(minutes=4)
    if (next_dt.hour * 60 + next_dt.minute) > SESSION_END_MIN or next_dt.date() != base_date:
        next_day = base_date + datetime.timedelta(days=1)
        next_dt = datetime.datetime(next_day.year, next_day.month, next_day.day, 6, 30, tzinfo=WARSAW_TZ)
        return next_dt, "06:30 (po przerwie 23:54➔06:30)", True

    return next_dt, next_dt.strftime("%H:%M"), False


def assign_sessions_and_night_breaks(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy().reset_index(drop=True)
    mins_list = [parse_time_to_minutes(t) for t in df["draw_time"]]
    dates_list = df["draw_date"].tolist()

    session_ids = []
    night_break_before = []
    curr_session = 1

    for i in range(len(df)):
        if i == 0:
            session_ids.append(curr_session)
            night_break_before.append(False)
            continue

        m_prev, m_curr = mins_list[i - 1], mins_list[i]
        d_prev, d_curr = dates_list[i - 1], dates_list[i]

        is_break = False
        if m_prev is not None and m_curr is not None:
            if m_curr < m_prev or (m_curr - m_prev) > 60:
                is_break = True
        if d_prev and d_curr and d_prev != d_curr:
            is_break = True

        if is_break:
            curr_session += 1
            night_break_before.append(True)
        else:
            night_break_before.append(False)
        session_ids.append(curr_session)

    df["draw_mins"] = mins_list
    df["session_id"] = session_ids
    df["night_break_before"] = night_break_before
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


def payout_for_hits(hits: int, mult_table: dict, stake: float) -> float:
    return stake * mult_table.get(hits, 0.0)


def compute_gap_stats(hit_indices: list, total_trials: int) -> dict:
    """Liczba kolejnych pudeł między trafieniami (0 = trafienie po trafieniu) + udział serii <=10 los."""
    if total_trials <= 0:
        return {
            "hits": 0, "current_gap": 0, "avg_gap": None, "median_gap": None,
            "min_gap": None, "max_gap": 0, "pct_within_10": 0.0,
            "cnt_within_10": 0, "closed_series": 0, "last_gaps": [],
        }
    if not hit_indices:
        return {
            "hits": 0, "current_gap": total_trials, "avg_gap": None, "median_gap": None,
            "min_gap": None, "max_gap": total_trials, "pct_within_10": 0.0,
            "cnt_within_10": 0, "closed_series": 0, "last_gaps": [],
        }

    gaps_between = [hit_indices[i] - hit_indices[i - 1] - 1 for i in range(1, len(hit_indices))]
    leading_gap = int(hit_indices[0])
    current_gap = int((total_trials - 1) - hit_indices[-1])

    closed_series = len(gaps_between)
    cnt_le_10 = sum(1 for g in gaps_between if g <= 9)
    pct_le_10 = (cnt_le_10 / closed_series * 100.0) if closed_series > 0 else 0.0

    if gaps_between:
        avg_gap = float(np.mean(gaps_between))
        median_gap = float(np.median(gaps_between))
        min_gap = int(np.min(gaps_between))
        max_gap = int(max(int(np.max(gaps_between)), leading_gap, current_gap))
    else:
        avg_gap = median_gap = min_gap = None
        max_gap = int(max(leading_gap, current_gap))

    return {
        "hits": len(hit_indices),
        "current_gap": current_gap,
        "avg_gap": avg_gap,
        "median_gap": median_gap,
        "min_gap": min_gap,
        "max_gap": max_gap,
        "pct_within_10": pct_le_10,
        "cnt_within_10": cnt_le_10,
        "closed_series": closed_series,
        "last_gaps": gaps_between[-10:],
    }


# =====================================================================
# POBIERANIE 1500 LOSOWAŃ KENO (CACHE 30s + PRZERWY NOCNE)
# =====================================================================
@st.cache_data(ttl=30)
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
    now_pl = datetime.datetime.now(WARSAW_TZ)

    url_plan = [("https://wynikikeno.pl/", "")]
    for days_back in range(0, 11):
        target_date = now_pl - datetime.timedelta(days=days_back)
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
        df["nr_int"] = df["nr_int"].astype(np.int64)
        df = assign_sessions_and_night_breaks(df)
        n_sessions = int(df["session_id"].nunique())
        fetched_at = now_pl.strftime("%H:%M:%S")
        return (
            df,
            f"🟢 Załadowano {len(df)} losowań ({n_sessions} sesji dziennych, przerwa 23:54➔06:30) • {fetched_at}",
        )

    return pd.DataFrame(), "Nie udało się pobrać danych archiwalnych ze strony wynikikeno.pl."


# =====================================================================
# SZYBKI SILNIK V22 (100% LOGIKI V22 + PRZERWA NOCNA + OOS 1500)
# =====================================================================
def build_fast_data(draw_ids, draw_dates, draw_times, numbers_tuple, session_ids):
    n = len(draw_ids)
    pos_matrix = np.array(numbers_tuple, dtype=np.int16)
    sessions = np.array(session_ids, dtype=np.int32)
    ids_int = np.array([int(x) for x in draw_ids], dtype=np.int64)
    sets_list = [set(row) for row in numbers_tuple]

    num_present = np.zeros((n, 71), dtype=np.int16)
    num_repeat_next = np.zeros((n, 71), dtype=np.int16)
    pos_hit_next = np.zeros((n, 20), dtype=np.int16)
    valid_trans = np.zeros(n, dtype=np.int16)

    for i in range(n):
        nums = pos_matrix[i]
        num_present[i, nums] = 1
        if i + 1 < n and sessions[i] == sessions[i + 1]:
            valid_trans[i] = 1
            nxt_s = sets_list[i + 1]
            for p in range(20):
                b = int(nums[p])
                if b in nxt_s:
                    pos_hit_next[i, p] = 1
                    num_repeat_next[i, b] = 1

    prefix_num = np.vstack([np.zeros((1, 71), dtype=np.int32), np.cumsum(num_present, axis=0)])
    prefix_rep = np.vstack([np.zeros((1, 71), dtype=np.int32), np.cumsum(num_repeat_next, axis=0)])
    prefix_pos_hit = np.vstack([np.zeros((1, 20), dtype=np.int32), np.cumsum(pos_hit_next, axis=0)])
    prefix_valid_trans = np.concatenate([[0], np.cumsum(valid_trans, dtype=np.int32)])

    return {
        "n": n,
        "pos_matrix": pos_matrix,
        "num_present": num_present,
        "pos_hit_next": pos_hit_next,
        "valid_trans": valid_trans,
        "prefix_num": prefix_num,
        "prefix_rep": prefix_rep,
        "prefix_pos_hit": prefix_pos_hit,
        "prefix_valid_trans": prefix_valid_trans,
        "sessions": sessions,
        "sets_list": sets_list,
        "ids": list(draw_ids),
        "ids_int": ids_int,
        "dates": list(draw_dates),
        "times": list(draw_times),
    }


def score_v22_at_step(
    t_idx: int,
    w_size: int,
    data: dict,
    white_hits_w_arr: np.ndarray,
    m_col_mat: np.ndarray,
    blue_hit_mat: np.ndarray,
    prefix_blue_hit: np.ndarray,
    collect_details: bool = False,
):
    """
    Dokładne odwzorowanie funkcji `score_at_t` z algorytmu V22 z poszanowaniem
    przerwy nocnej 23:54 -> 06:30 i w pełnej prędkości NumPy.
    """
    pos_matrix = data["pos_matrix"]
    sessions = data["sessions"]
    prefix_pos_hit = data["prefix_pos_hit"]
    prefix_valid_trans = data["prefix_valid_trans"]
    prefix_num = data["prefix_num"]
    prefix_rep = data["prefix_rep"]
    pos_hit_next = data["pos_hit_next"]
    num_present = data["num_present"]

    w_start = max(0, t_idx - w_size + 1)
    w15_start = max(0, t_idx - 14)
    start_b = max(0, t_idx - w_size)

    trans_count = max(1, int(prefix_valid_trans[t_idx] - prefix_valid_trans[w_start]))
    n15_trans = max(1, int(prefix_valid_trans[t_idx] - prefix_valid_trans[w15_start]))
    blue_steps_avail = max(1, int(prefix_valid_trans[t_idx] - prefix_valid_trans[start_b]))

    curr_nums = pos_matrix[t_idx]
    white_hits_w = white_hits_w_arr[t_idx]
    white_hits_15 = prefix_pos_hit[t_idx] - prefix_pos_hit[w15_start]
    max_w15_in_draw = int(white_hits_15.max()) if int(white_hits_15.max()) > 0 else 5

    m_col_now = m_col_mat[t_idx]
    blue_col_hits = prefix_blue_hit[t_idx] - prefix_blue_hit[start_b]
    blue_col_rec2 = prefix_blue_hit[t_idx] - prefix_blue_hit[max(0, t_idx - 2)]
    blue_col_rec3 = prefix_blue_hit[t_idx] - prefix_blue_hit[max(0, t_idx - 3)]

    orig_pos_hits_bwin = prefix_pos_hit[t_idx] - prefix_pos_hit[start_b]
    orig_pos_rec2 = prefix_pos_hit[t_idx] - prefix_pos_hit[max(0, t_idx - 2)]
    orig_pos_rec3 = prefix_pos_hit[t_idx] - prefix_pos_hit[max(0, t_idx - 3)]

    same_prev1 = (t_idx >= 1) and (sessions[t_idx] == sessions[t_idx - 1])
    same_prev2 = (t_idx >= 2) and (sessions[t_idx] == sessions[t_idx - 2])

    prev1_blue_hits = blue_hit_mat[t_idx - 1] if same_prev1 else None
    sq_1_ago = pos_hit_next[t_idx - 1] if same_prev1 else None
    sq_2_ago = pos_hit_next[t_idx - 2] if same_prev2 else None

    prev_pos_of_ball = np.zeros(71, dtype=np.int16)
    if same_prev1:
        prev_pos_of_ball[pos_matrix[t_idx - 1]] = np.arange(1, 21, dtype=np.int16)
    prev2_present = num_present[t_idx - 2] if same_prev2 else None

    # Najczęstsze wartości (mode) na pozycjach 1..20 w oknie W (identyczne z pd.Series.mode().iloc[0])
    min_thr = 3 if w_size >= 12 else 2
    mode_vals = np.empty(20, dtype=np.int16)
    mode_cnts = np.empty(20, dtype=np.int16)
    all_modes_mask = np.zeros(71, dtype=np.int8)
    win_slice = pos_matrix[w_start : t_idx + 1]
    for p_i in range(20):
        bc = np.bincount(win_slice[:, p_i])
        mv = int(np.argmax(bc))
        mc = int(bc[mv])
        mode_vals[p_i] = mv
        mode_cnts[p_i] = mc
        if mc >= min_thr:
            all_modes_mask[mv] = 1

    win_ball_freq = prefix_num[t_idx + 1] - prefix_num[w_start]
    win_ball_t1 = prefix_rep[t_idx] - prefix_rep[w_start]
    ball_15_freq = prefix_num[t_idx + 1] - prefix_num[w15_start]
    ball_15_t1 = prefix_rep[t_idx] - prefix_rep[w15_start]

    min_strong_white_hits = max(2, int(round(trans_count * 0.34)))
    min_hot_t1 = max(2, int(round(w_size * 0.20)))

    ranked_tuples = []
    details_list = [] if collect_details else None

    for p_i in range(20):
        pos_nr = p_i + 1
        ball = int(curr_nums[p_i])

        m_col = int(m_col_now[p_i])
        m_idx = m_col - 1
        pos_white_hits = int(white_hits_w[p_i])
        b_hits_cnt = int(blue_col_hits[m_idx])
        b_hit_rate = b_hits_cnt / blue_steps_avail
        b_r2 = int(blue_col_rec2[m_idx])
        b_r3 = int(blue_col_rec3[m_idx])

        pos_white_rate = pos_white_hits / trans_count
        w15_hits = int(white_hits_15[p_i])
        w15_rate = w15_hits / n15_trans

        orig_bwin_cnt = int(orig_pos_hits_bwin[p_i])
        orig_bwin_rate = orig_bwin_cnt / blue_steps_avail
        o_r2 = int(orig_pos_rec2[p_i])
        o_r3 = int(orig_pos_rec3[p_i])

        source_pos = int(prev_pos_of_ball[ball])
        in_prev1 = (source_pos > 0)
        in_prev2 = (prev2_present is not None and prev2_present[ball] > 0)
        exact_same_pos_in_t1 = (source_pos == pos_nr)

        source_white_hits = 0
        source_w15_hits = 0
        is_transfer_from_strong_pos = False
        if in_prev1 and source_pos != pos_nr:
            s_idx = source_pos - 1
            source_white_hits = int(white_hits_w[s_idx])
            source_w15_hits = int(white_hits_15[s_idx])
            if (
                abs(source_pos - pos_nr) <= 2
                and m_col <= 15
                and b_hit_rate >= 0.25
                and (source_white_hits >= min_strong_white_hits or source_w15_hits >= max_w15_in_draw - 1)
            ):
                is_transfer_from_strong_pos = True

        eff_pos_white_hits = max(pos_white_hits, int(round(source_white_hits * 0.80))) if is_transfer_from_strong_pos else pos_white_hits
        eff_pos_white_rate = eff_pos_white_hits / trans_count
        eff_w15_hits = max(w15_hits, source_w15_hits) if is_transfer_from_strong_pos else w15_hits

        sq_d1 = bool(sq_1_ago[p_i]) if sq_1_ago is not None else False
        sq_d2 = bool(sq_2_ago[p_i]) if sq_2_ago is not None else False
        sq_n1 = False
        if sq_1_ago is not None:
            if p_i > 0 and sq_1_ago[p_i - 1]:
                sq_n1 = True
            elif p_i < 19 and sq_1_ago[p_i + 1]:
                sq_n1 = True

        b_u1 = bool(prev1_blue_hits[m_idx]) if prev1_blue_hits is not None else False
        b_adj1 = False
        if prev1_blue_hits is not None:
            if m_idx > 0 and prev1_blue_hits[m_idx - 1]:
                b_adj1 = True
            elif m_idx < 19 and prev1_blue_hits[m_idx + 1]:
                b_adj1 = True

        ball_freq_in_win = int(win_ball_freq[ball])
        ball_freq_rate = ball_freq_in_win / w_size
        ball_t1_in_win = int(win_ball_t1[ball])
        ball_t1_15 = int(ball_15_t1[ball])
        ball_f_15 = int(ball_15_freq[ball])

        has_direct_t1_square = (sq_d1 or b_u1 or is_transfer_from_strong_pos)
        is_dead_blue_col = (b_hit_rate < 0.25 and b_r2 == 0)
        has_recent_activity = (o_r2 >= 1) or (b_r2 >= 1) or has_direct_t1_square

        is_top_w15_leader = (w15_hits >= max(5, max_w15_in_draw - 1))
        is_very_weak_in_15 = (eff_w15_hits <= 2 and n15_trans >= 12)
        is_bottom_blue_rank = (m_col >= 17 and b_hit_rate < 0.35)

        has_strong_base = (
            not is_very_weak_in_15
            and not is_bottom_blue_rank
            and (
                (eff_pos_white_hits >= min_strong_white_hits and not is_dead_blue_col)
                or (is_top_w15_leader and (has_recent_activity or o_r3 >= 1) and not is_dead_blue_col)
                or is_transfer_from_strong_pos
            )
        )

        is_true_series_king = (
            in_prev1
            and (sq_d1 or exact_same_pos_in_t1 or is_transfer_from_strong_pos)
            and has_strong_base
            and not is_dead_blue_col
            and m_col <= 15
            and (pos_white_rate >= 0.35 or w15_rate >= 0.40 or is_transfer_from_strong_pos)
            and ((in_prev2 and sq_d2) or (ball_t1_in_win >= min_hot_t1) or (ball_t1_15 >= 2))
        )

        is_sweet_spot_ball = (0.33 <= ball_freq_rate <= 0.58 and (ball_t1_in_win >= 2 or ball_t1_15 >= 2))
        is_overheated_ball = (ball_freq_rate > 0.62 and not (in_prev1 and sq_d1))

        is_disqualified = False
        verdict_str = "🔥 Lider Pozycji"

        if is_true_series_king:
            verdict_str = "👑 POTWIERDZONA SERIA (🔴+⬜)"
        elif is_transfer_from_strong_pos and not is_very_weak_in_15:
            verdict_str = f"🔄 Transfer Serii 🔴 z Poz.{source_pos:02d}"
        elif is_top_w15_leader and has_recent_activity and not is_dead_blue_col and not is_bottom_blue_rank:
            verdict_str = f"🏆 Lider Tabeli 15 ({w15_hits}/{n15_trans} ⬜)"
        else:
            if is_very_weak_in_15:
                is_disqualified = True
                verdict_str = f"❌ Słaba w Tab.15 ({w15_hits}/{n15_trans} ⬜)"
            elif is_bottom_blue_rank:
                is_disqualified = True
                verdict_str = f"❌ Słabe 🟦M.{m_col:02d} ({b_hits_cnt}/{blue_steps_avail})"
            elif o_r2 == 0 and b_r2 == 0:
                is_disqualified = True
                verdict_str = "❄️ Wygasła (0 traf. w 2 ost.)"
            elif not has_direct_t1_square and ball_t1_15 == 0 and not is_top_w15_leader:
                is_disqualified = True
                verdict_str = "⏳ Brak kwadratu T-1 i 0x powt."
            elif is_dead_blue_col and not sq_d1:
                is_disqualified = True
                verdict_str = f"❌ Zimna 🟦M.{m_col:02d} ({b_hits_cnt}/{blue_steps_avail})"
            elif not has_strong_base:
                is_disqualified = True
                verdict_str = f"❌ Słaba baza Poz.{pos_nr:02d} ({pos_white_hits}/{trans_count}⬜)"
            elif o_r3 == 0 and b_r3 == 0:
                is_disqualified = True
                verdict_str = "❄️ Martwa od 3 gier"

        if 0.35 <= eff_pos_white_rate <= 0.62:
            pts_white_pos = 21.0
        elif eff_pos_white_rate > 0.62:
            pts_white_pos = 17.0
        else:
            pts_white_pos = min(16.0, (eff_pos_white_rate / 0.35) * 16.0)

        w15_rel_ratio = eff_w15_hits / max(1.0, float(max_w15_in_draw))
        pts_w15_stability = round(min(13.0, w15_rel_ratio * 13.0), 1) if eff_w15_hits >= 4 else 0.0
        pts_blue_col = min(15.0, (b_hit_rate / 0.48) * 15.0) + min(3.0, (orig_bwin_rate / 0.45) * 3.0)

        if sq_d1 and b_u1:
            pts_now_sq = 16.0
            path_str = "⬜+🟦 Podwójny kwadrat pod nią!"
        elif sq_d1:
            pts_now_sq = 13.5
            path_str = "⬜ Biały kwadrat pod nią!"
        elif b_u1:
            pts_now_sq = 12.5
            path_str = "🟦 Niebieski kwadrat pod nią!"
        elif is_transfer_from_strong_pos:
            pts_now_sq = 12.0
            path_str = f"🔄🔴 Przeszła z ⬜ Poz.{source_pos:02d}!"
        elif is_top_w15_leader and (o_r2 >= 1 or b_r2 >= 1 or sq_n1):
            pts_now_sq = 9.5
            path_str = f"🏆 Lider 15 ({w15_hits}/{n15_trans}) aktywny"
        elif sq_d2 and (sq_n1 or b_adj1):
            pts_now_sq = 6.0
            path_str = "Kwadrat w t-2 i obok"
        elif o_r2 >= 1 or b_r2 >= 1:
            pts_now_sq = 4.0
            path_str = "Aktywna w t-2"
        else:
            pts_now_sq = 0.0
            path_str = "Brak trafień w 2 ost."

        score_pos_and_blue = round(min(64.0, pts_white_pos + pts_w15_stability + pts_blue_col + pts_now_sq), 1)

        is_exact_mode = (ball == int(mode_vals[p_i]) and int(mode_cnts[p_i]) >= min_thr)
        in_all_modes = bool(all_modes_mask[ball])
        pts_mode = 7.5 if (is_exact_mode and not is_disqualified) else (4.0 if (in_all_modes and not is_disqualified) else 0.0)

        sweet_ball_bonus = 5.5 if is_sweet_spot_ball else (-4.5 if is_overheated_ball else 0.0)
        pts_ball_t1 = min(15.0, max(0.0, (ball_t1_in_win * 4.2) + (ball_t1_15 * 2.5) + sweet_ball_bonus))
        score_ball_power = round(min(22.0, pts_mode + pts_ball_t1), 1)

        if is_true_series_king:
            pts_series = 13.5
            path_str += " | 👑 Seria"
        elif is_transfer_from_strong_pos:
            pts_series = 11.5
            path_str += f" | 🔥 Seria z P{source_pos:02d}"
        elif is_top_w15_leader and (has_direct_t1_square or ball_t1_15 >= 2):
            pts_series = 11.0
            path_str += f" | 🏆 Lider 15"
        elif is_sweet_spot_ball and has_direct_t1_square:
            pts_series = 10.0
            path_str += " | 🎯 Złota Fala"
        elif in_prev1 and has_direct_t1_square:
            pts_series = 6.5
            path_str += " | 🔴 z T-1"
        else:
            pts_series = 0.0

        raw_score = score_pos_and_blue + score_ball_power + pts_series
        final_score = round(max(5.0, raw_score - 55.0 if is_disqualified else raw_score), 1)

        is_disq_i = 1 if is_disqualified else 0
        has_sq_i = 1 if has_direct_t1_square else 0
        ranked_tuples.append((is_disq_i, -final_score, -eff_w15_hits, -has_sq_i, p_i, ball, m_col, final_score))

        if collect_details:
            mode_str = f"🎯 Lider P{pos_nr:02d} (x{int(mode_cnts[p_i])})" if is_exact_mode else ("⭐ Najcz." if in_all_modes else "-")
            w_disp_str = (
                f"{pos_white_hits}/{trans_count} (z P{source_pos:02d}) | 15: {w15_hits}/{n15_trans}"
                if is_transfer_from_strong_pos
                else f"{pos_white_hits}/{trans_count} ({pos_white_rate*100:.0f}%) | 15: {w15_hits}/{n15_trans}"
            )
            details_list.append({
                "_sort_key": (is_disq_i, -final_score, -eff_w15_hits, -has_sq_i, p_i),
                "Pozycja": f"Poz. {pos_nr:02d} (🟦 M.{m_col:02d})",
                "Kula": ball,
                "Score": final_score,
                "Status V22": verdict_str,
                "⬜ Własne (W i 15)": w_disp_str,
                "🟦 Kolumna M": f"M.{m_col:02d}: {b_hits_cnt}/{blue_steps_avail} | St: {orig_bwin_cnt}/{blue_steps_avail}",
                "Pod pozycją": path_str,
                "Powt. T+1": f"{ball_t1_in_win}x (15: {ball_t1_15}x/{ball_f_15})",
                "Najczęstsza": mode_str,
            })

    ranked_tuples.sort()

    if collect_details:
        details_list.sort(key=lambda d: d["_sort_key"])
        for rank_i, d in enumerate(details_list, start=1):
            del d["_sort_key"]
            d["Typ #"] = f"#{rank_i}"
        cols_order = ["Typ #", "Pozycja", "Kula", "Score", "Status V22", "⬜ Własne (W i 15)", "🟦 Kolumna M", "Pod pozycją", "Powt. T+1", "Najczęstsza"]
        return pd.DataFrame(details_list)[cols_order]

    return ranked_tuples


def deterministic_random_pair(draw_id_int: int) -> tuple:
    """Deterministyczna kontrola losowa (3 różne liczby 1..70) przypięta do draw_id."""
    rng = np.random.default_rng(int(draw_id_int) * 1000003 + 7919)
    pick = rng.choice(70, size=3, replace=False) + 1
    return int(pick[0]), int(pick[1]), int(pick[2])


@st.cache_data(ttl=300)
def run_full_v22_oos_suite(draw_ids, draw_dates, draw_times, numbers_tuple, session_ids):
    """
    Przeprowadza pełny, uczciwy test walk-forward (Out-of-Sample) całego silnika V22
    na wszystkich 1500 losowaniach (8 okien + 2 warianty Super-Selektora + Random).
    """
    data = build_fast_data(draw_ids, draw_dates, draw_times, numbers_tuple, session_ids)
    n = data["n"]
    num_w = len(V22_WINDOWS)
    start_eval = 15

    # Macierze wyników wszystkich 8 okien dla wszystkich kroków t in [0..n-1]
    top8_balls = np.zeros((num_w, n, 8), dtype=np.int16)
    top5_pos = np.zeros((num_w, n, 5), dtype=np.int16)
    top5_mcol = np.zeros((num_w, n, 5), dtype=np.int16)
    top5_scores = np.zeros((num_w, n, 5), dtype=np.float32)

    # Przechowujemy też struktury pomocnicze dla detali Ranking 20 na ostatnim losowaniu
    live_ranking20_by_win = {}

    for wi, w_size in enumerate(V22_WINDOWS):
        white_hits_w_arr = np.zeros((n, 20), dtype=np.int16)
        m_col_mat = np.zeros((n, 20), dtype=np.int16)
        blue_hit_mat = np.zeros((n, 20), dtype=np.int16)

        for t_i in range(n):
            w_start = max(0, t_i - w_size + 1)
            wh = data["prefix_pos_hit"][t_i] - data["prefix_pos_hit"][w_start]
            white_hits_w_arr[t_i] = wh
            order = np.argsort(-wh, kind="mergesort")
            blue_hit_mat[t_i] = data["pos_hit_next"][t_i, order]
            m_col_mat[t_i, order] = np.arange(1, 21, dtype=np.int16)

        prefix_blue_hit = np.vstack([np.zeros((1, 20), dtype=np.int32), np.cumsum(blue_hit_mat, axis=0)])

        for t_idx in range(start_eval, n):
            rt = score_v22_at_step(
                t_idx, w_size, data, white_hits_w_arr, m_col_mat, blue_hit_mat, prefix_blue_hit, collect_details=False
            )
            for slot in range(8):
                top8_balls[wi, t_idx, slot] = rt[slot][5]
            for slot in range(5):
                top5_pos[wi, t_idx, slot] = rt[slot][4] + 1
                top5_mcol[wi, t_idx, slot] = rt[slot][6]
                top5_scores[wi, t_idx, slot] = rt[slot][7]

        live_ranking20_by_win[w_size] = score_v22_at_step(
            n - 1, w_size, data, white_hits_w_arr, m_col_mat, blue_hit_mat, prefix_blue_hit, collect_details=True
        )

    # Lista wszystkich poprawnych indeksów przejść T -> T+1 (bez przerw nocnych!)
    valid_t = [t for t in range(start_eval, n - 1) if data["valid_trans"][t] == 1]
    L = len(valid_t)
    sets_list = data["sets_list"]

    # Trafienia slotów (0..4) oraz par (0..9) wzdłuż ciągu valid_t[0..L-1]
    slot_hit_v = np.zeros((num_w, L, 5), dtype=np.int8)
    pair_any_v = np.zeros((num_w, L, 10), dtype=np.int8)
    pair_both_v = np.zeros((num_w, L, 10), dtype=np.int8)
    top5_2p_v = np.zeros((num_w, L), dtype=np.int8)
    top5_any_v = np.zeros((num_w, L), dtype=np.int8)

    for k, t in enumerate(valid_t):
        nxt_s = sets_list[t + 1]
        for wi in range(num_w):
            h = [1 if int(top8_balls[wi, t, s]) in nxt_s else 0 for s in range(5)]
            slot_hit_v[wi, k, :] = h
            hc = h[0] + h[1] + h[2] + h[3] + h[4]
            if hc >= 1:
                top5_any_v[wi, k] = 1
            if hc >= 2:
                top5_2p_v[wi, k] = 1
            for ci, (ic, jc) in enumerate(ALL_PAIR_COMBOS):
                ch = h[ic] + h[jc]
                if ch >= 1:
                    pair_any_v[wi, k, ci] = 1
                if ch == 2:
                    pair_both_v[wi, k, ci] = 1

    # Sumy prefiksowe wzdłuż valid_t -> O(1) dla każdego kroku walk-forward!
    pref_slot = np.concatenate([np.zeros((num_w, 1, 5), dtype=np.int32), np.cumsum(slot_hit_v, axis=1)], axis=1)
    pref_pany = np.concatenate([np.zeros((num_w, 1, 10), dtype=np.int32), np.cumsum(pair_any_v, axis=1)], axis=1)
    pref_pboth = np.concatenate([np.zeros((num_w, 1, 10), dtype=np.int32), np.cumsum(pair_both_v, axis=1)], axis=1)
    pref_t5_2p = np.concatenate([np.zeros((num_w, 1), dtype=np.int32), np.cumsum(top5_2p_v, axis=1)], axis=1)
    pref_t5_any = np.concatenate([np.zeros((num_w, 1), dtype=np.int32), np.cumsum(top5_any_v, axis=1)], axis=1)

    def select_v22_at_k(k_ref: int, t_target: int, mode: str):
        """
        Wybiera zwycięskie okno i 3 kolumny (s1, s2, s3) używając WYŁĄCZNIE
        zakończonych gier [k_ref - 20 .. k_ref - 1]. Zero wycieku przyszłości!
        """
        k10 = k_ref - 10
        k20 = k_ref - 20
        k4 = k_ref - 4
        k3 = k_ref - 3

        win_summaries = {}
        best_wi = 0
        best_power = -1e18

        for wi, w_val in enumerate(V22_WINDOWS):
            sh10 = pref_slot[wi, k_ref] - pref_slot[wi, k10]
            sh3 = pref_slot[wi, k_ref] - pref_slot[wi, k3]
            pa10 = pref_pany[wi, k_ref] - pref_pany[wi, k10]
            pb10 = pref_pboth[wi, k_ref] - pref_pboth[wi, k10]
            pr4 = pref_pany[wi, k_ref] - pref_pany[wi, k4]
            pb20 = pref_pboth[wi, k_ref] - pref_pboth[wi, k20]
            pa20 = pref_pany[wi, k_ref] - pref_pany[wi, k20]
            t5_2p = int(pref_t5_2p[wi, k_ref] - pref_t5_2p[wi, k10])
            t5_any = int(pref_t5_any[wi, k_ref] - pref_t5_any[wi, k10])

            best_ci = 0
            best_ckey = None
            for ci, (ic, jc) in enumerate(ALL_PAIR_COMBOS):
                if mode == "orig":
                    ckey = (
                        int(pa10[ci] * 3 + pb10[ci] * 4 + pr4[ci] * 3),
                        int(sh10[ic] + sh10[jc] + sh3[ic] + sh3[jc]),
                        int(pb20[ci]),
                        int(pa20[ci]),
                    )
                else:
                    # Tryb pod 2/2: priorytet pełnych dubletów 2z2 w 20 i 10 grach
                    ckey = (
                        int(pb20[ci] * 5 + pb10[ci] * 6),
                        int(pa10[ci] * 2 + pr4[ci]),
                        int(sh10[ic] + sh10[jc]),
                        int(pa20[ci]),
                    )
                if best_ckey is None or ckey > best_ckey:
                    best_ckey = ckey
                    best_ci = ci

            c1, c2 = ALL_PAIR_COMBOS[best_ci]
            if (sh10[c2], sh3[c2]) > (sh10[c1], sh3[c1]):
                s1, s2 = c2, c1
            else:
                s1, s2 = c1, c2

            rem = [s for s in range(5) if s not in (s1, s2)]
            s3 = max(rem, key=lambda s: (int(sh10[s]), int(sh3[s]), float(top5_scores[wi, t_target, s])))

            if mode == "orig":
                power = (
                    float(pa10[best_ci]) * 12.0
                    + float(pb10[best_ci]) * 15.0
                    + float(pr4[best_ci]) * 10.0
                    + float(t5_2p) * 8.0
                    + float(sh10[s1]) * 4.0
                )
            else:
                power = (
                    float(pb20[best_ci]) * 18.0
                    + float(pb10[best_ci]) * 24.0
                    + float(t5_2p) * 6.0
                    + float(pa10[best_ci]) * 4.0
                )

            win_summaries[w_val] = {
                "wi": wi,
                "w_val": w_val,
                "power": power,
                "s1": s1, "s2": s2, "s3": s3,
                "s1_h10": int(sh10[s1]), "s2_h10": int(sh10[s2]), "s3_h10": int(sh10[s3]),
                "pair_any_10": int(pa10[best_ci]),
                "pair_both_10": int(pb10[best_ci]),
                "pair_both_20": int(pb20[best_ci]),
                "top5_2plus_10": t5_2p,
                "top5_any_10": t5_any,
                "b1": int(top8_balls[wi, t_target, s1]),
                "b2": int(top8_balls[wi, t_target, s2]),
                "b3": int(top8_balls[wi, t_target, s3]),
                "b3_score": float(top5_scores[wi, t_target, s3]),
                "slot_hits_10": [int(x) for x in sh10],
            }

            if power > best_power:
                best_power = power
                best_wi = wi

        return V22_WINDOWS[best_wi], win_summaries

    # =================================================================
    # PEŁNA PĘTLA WALK-FORWARD (OOS) NA ~1450 LOSOWANIACH
    # =================================================================
    bt_start_k = 20
    oos_logs = {
        "v22_orig": [],
        "v22_22": [],
        "random": [],
    }
    for w_val in V22_WINDOWS:
        oos_logs[f"W{w_val}"] = []

    for k in range(bt_start_k, L):
        t = valid_t[k]
        nxt_s = sets_list[t + 1]
        targ_id = data["ids"][t + 1]
        targ_time = data["times"][t + 1]
        sess_nxt = int(data["sessions"][t + 1])

        # 1) V22 Oryginalny OOS
        w_o, sum_o = select_v22_at_k(k, t, mode="orig")
        io = sum_o[w_o]
        wi_o = io["wi"]
        rem_o = [s for s in range(5) if s not in (io["s1"], io["s2"], io["s3"])]
        b1, b2, b3 = io["b1"], io["b2"], io["b3"]
        b4, b5 = int(top8_balls[wi_o, t, rem_o[0]]), int(top8_balls[wi_o, t, rem_o[1]])
        fl = (b1 in nxt_s, b2 in nxt_s, b3 in nxt_s, b4 in nxt_s, b5 in nxt_s)
        oos_logs["v22_orig"].append({
            "trial_idx": k - bt_start_k,
            "session_id": sess_nxt,
            "target_id": targ_id,
            "target_time": targ_time,
            "meta_tag": f"O{w_o} #{io['s1']+1}+#{io['s2']+1}",
            "top5": (b1, b2, b3, b4, b5),
            "flags": fl,
            "c2": int(fl[0]) + int(fl[1]),
            "c3": int(fl[0]) + int(fl[1]) + int(fl[2]),
            "hit_22": fl[0] and fl[1],
            "hit_33": fl[0] and fl[1] and fl[2],
            "hit_2p3": (int(fl[0]) + int(fl[1]) + int(fl[2])) >= 2,
        })

        # 2) V22 Tryb pod 2/2 OOS
        w_d, sum_d = select_v22_at_k(k, t, mode="both22")
        id_ = sum_d[w_d]
        wi_d = id_["wi"]
        rem_d = [s for s in range(5) if s not in (id_["s1"], id_["s2"], id_["s3"])]
        b1, b2, b3 = id_["b1"], id_["b2"], id_["b3"]
        b4, b5 = int(top8_balls[wi_d, t, rem_d[0]]), int(top8_balls[wi_d, t, rem_d[1]])
        fl = (b1 in nxt_s, b2 in nxt_s, b3 in nxt_s, b4 in nxt_s, b5 in nxt_s)
        oos_logs["v22_22"].append({
            "trial_idx": k - bt_start_k,
            "session_id": sess_nxt,
            "target_id": targ_id,
            "target_time": targ_time,
            "meta_tag": f"O{w_d} #{id_['s1']+1}+#{id_['s2']+1}",
            "top5": (b1, b2, b3, b4, b5),
            "flags": fl,
            "c2": int(fl[0]) + int(fl[1]),
            "c3": int(fl[0]) + int(fl[1]) + int(fl[2]),
            "hit_22": fl[0] and fl[1],
            "hit_33": fl[0] and fl[1] and fl[2],
            "hit_2p3": (int(fl[0]) + int(fl[1]) + int(fl[2])) >= 2,
        })

        # 3) 8 stałych okien V22 (Typ #1 + Typ #2)
        for wi, w_val in enumerate(V22_WINDOWS):
            b1, b2, b3, b4, b5 = [int(top8_balls[wi, t, s]) for s in range(5)]
            fl = (b1 in nxt_s, b2 in nxt_s, b3 in nxt_s, b4 in nxt_s, b5 in nxt_s)
            oos_logs[f"W{w_val}"].append({
                "trial_idx": k - bt_start_k,
                "session_id": sess_nxt,
                "target_id": targ_id,
                "target_time": targ_time,
                "meta_tag": f"O{w_val} #1+#2",
                "top5": (b1, b2, b3, b4, b5),
                "flags": fl,
                "c2": int(fl[0]) + int(fl[1]),
                "c3": int(fl[0]) + int(fl[1]) + int(fl[2]),
                "hit_22": fl[0] and fl[1],
                "hit_33": fl[0] and fl[1] and fl[2],
                "hit_2p3": (int(fl[0]) + int(fl[1]) + int(fl[2])) >= 2,
            })

        # 4) Kontrola Losowa (Random 2/70, deterministyczna po draw_id)
        r1, r2, r3 = deterministic_random_pair(int(data["ids_int"][t]))
        fl_r = (r1 in nxt_s, r2 in nxt_s, r3 in nxt_s, False, False)
        oos_logs["random"].append({
            "trial_idx": k - bt_start_k,
            "session_id": sess_nxt,
            "target_id": targ_id,
            "target_time": targ_time,
            "meta_tag": "Losowe",
            "top5": (r1, r2, r3, 0, 0),
            "flags": fl_r,
            "c2": int(fl_r[0]) + int(fl_r[1]),
            "c3": int(fl_r[0]) + int(fl_r[1]) + int(fl_r[2]),
            "hit_22": fl_r[0] and fl_r[1],
            "hit_33": fl_r[0] and fl_r[1] and fl_r[2],
            "hit_2p3": (int(fl_r[0]) + int(fl_r[1]) + int(fl_r[2])) >= 2,
        })

    # =================================================================
    # PREDYKCJA NA ŻYWO (t = n - 1 -> PRZYSZŁE LOSOWANIE target_draw_id)
    # =================================================================
    live_best_w_orig, live_summaries_orig = select_v22_at_k(L, n - 1, mode="orig")
    live_best_w_22, live_summaries_22 = select_v22_at_k(L, n - 1, mode="both22")

    # Zgodność 8 okien na żywo
    consensus_ball_windows = defaultdict(list)
    consensus_ball_scores = defaultdict(float)
    for wi, w_val in enumerate(V22_WINDOWS):
        for s_i in range(5):
            b_num = int(top8_balls[wi, n - 1, s_i])
            consensus_ball_windows[b_num].append(w_val)
            consensus_ball_scores[b_num] += float(top5_scores[wi, n - 1, s_i]) * (1.25 if s_i < 3 else 0.9)

    return {
        "n": n,
        "valid_t": valid_t,
        "top8_balls": top8_balls,
        "top5_pos": top5_pos,
        "top5_mcol": top5_mcol,
        "top5_scores": top5_scores,
        "oos_logs": oos_logs,
        "live_best_w_orig": live_best_w_orig,
        "live_summaries_orig": live_summaries_orig,
        "live_best_w_22": live_best_w_22,
        "live_summaries_22": live_summaries_22,
        "consensus_ball_windows": dict(consensus_ball_windows),
        "consensus_ball_scores": dict(consensus_ball_scores),
        "live_ranking20_by_win": live_ranking20_by_win,
    }


def summarize_oos_log(log_list: list, stake: float) -> dict:
    trials = len(log_list)
    idx_22 = [i for i, r in enumerate(log_list) if r["hit_22"]]
    idx_33 = [i for i, r in enumerate(log_list) if r["hit_33"]]
    idx_2p3 = [i for i, r in enumerate(log_list) if r["hit_2p3"]]
    min1_cnt = sum(1 for r in log_list if r["c2"] >= 1)

    win2 = sum(payout_for_hits(r["c2"], KENO_PAYOUT_MULT_2, stake) for r in log_list)
    win3 = sum(payout_for_hits(r["c3"], KENO_PAYOUT_MULT_3, stake) for r in log_list)
    cost = trials * stake
    net2 = win2 - cost
    roi2 = (net2 / cost * 100.0) if cost > 0 else 0.0
    net3 = win3 - cost

    pct_22 = (len(idx_22) / trials * 100.0) if trials > 0 else 0.0
    pct_min1 = (min1_cnt / trials * 100.0) if trials > 0 else 0.0
    pct_33 = (len(idx_33) / trials * 100.0) if trials > 0 else 0.0

    return {
        "trials": trials,
        "hits_22": len(idx_22),
        "pct_22": pct_22,
        "z_22": z_score_prop(len(idx_22), trials, PROB_2_2_T1),
        "pct_min1": pct_min1,
        "hits_33": len(idx_33),
        "pct_33": pct_33,
        "gap_22": compute_gap_stats(idx_22, trials),
        "gap_2p3": compute_gap_stats(idx_2p3, trials),
        "gap_33": compute_gap_stats(idx_33, trials),
        "net2": net2,
        "roi2": roi2,
        "net3": net3,
    }


# =====================================================================
# KOMPONENT WIZUALNY: MOBILNA MAPA KAFELKÓW + TABELA OOS (ŻÓŁTY >12)
# =====================================================================
def render_oos_heatmap_and_table(
    log_list: list,
    model_name: str,
    next_top5: tuple,
    next_meta_tag: str,
    next_draw_id: int,
    next_time_short: str,
    alert_22: int,
    n_games: int,
    stake: float,
):
    if not log_list:
        st.info("Brak danych OOS.")
        return

    # Ciągłe liczenie odstępów na pełnych ~1450 losowaniach
    gap_22 = 0
    enriched = []
    for r in log_list:
        gap_22 = 0 if r["hit_22"] else (gap_22 + 1)
        is_warn = (not r["hit_22"]) and (gap_22 > alert_22)
        net_s = payout_for_hits(r["c2"], KENO_PAYOUT_MULT_2, stake) - stake
        enriched.append({**r, "gap_22": gap_22, "is_warn": is_warn, "net_step": net_s})

    slice_rows = enriched[-n_games:] if len(enriched) > n_games else enriched
    total_n = len(slice_rows)
    cnt_22 = sum(1 for r in slice_rows if r["hit_22"])
    cnt_33 = sum(1 for r in slice_rows if r["hit_33"])
    cnt_min1 = sum(1 for r in slice_rows if r["c2"] >= 1)
    akt_gap = slice_rows[-1]["gap_22"]
    max_gap_slice = max(r["gap_22"] for r in slice_rows)
    akt_warn = akt_gap > alert_22

    slice_net = sum(r["net_step"] for r in slice_rows)
    slice_roi = (slice_net / (total_n * stake) * 100.0) if total_n > 0 else 0.0
    net_cls = "hl-green" if slice_net >= 0 else "hl-red"

    cols_per_row = 30
    tiles_html = []
    for r in slice_rows:
        t5 = r["top5"]
        if r["hit_33"]:
            t_cls, r_lbl = "t-cyan", "3/3★"
        elif r["hit_22"]:
            t_cls, r_lbl = "t-red", "2/2"
        elif r["is_warn"]:
            t_cls, r_lbl = "t-yellow", f"{r['c2']}/2"
        elif r["hit_2p3"]:
            t_cls, r_lbl = "t-green", "2/3 (poboczne)"
        else:
            t_cls, r_lbl = "t-miss", f"{r['c2']}/2"

        tip = (
            f"Los. #{r['target_id']} ({r['target_time']}) [{r['meta_tag']}] | "
            f"Dwójka: {t5[0]:02d}-{t5[1]:02d} (+{t5[2]:02d}) | Wyn: {r_lbl} | "
            f"Odst.2: {'TRAF' if r['hit_22'] else r['gap_22']}"
        )
        tiles_html.append(f"<div class='tile {t_cls}' title='{tip}'></div>")

    next_odst_html = (
        f"<div class='odst-next'>NOWY</div><div class='odst-next-warn'>&#9888;akt:{akt_gap}</div>"
        if akt_warn
        else f"<div class='odst-next'>NOWY</div><div class='odst-next-sub'>akt:{akt_gap}</div>"
    )
    rows_html = [
        f"<tr class='row-next'>"
        f"<td class='col-los'><div class='los-id' style='color:#7dd3fc;'>&#9654; {next_draw_id}</div>"
        f"<div class='los-tm'>{next_time_short} <span class='meta-chip'>{next_meta_tag}</span></div></td>"
        f"<td class='col-tri'><div class='tri-wrap'>"
        f"<span class='pair-grp'><span class='pill pill-next-tr'>{next_top5[0]:02d}</span>"
        f"<span class='pill pill-next-tr'>{next_top5[1]:02d}</span></span>"
        f"<span class='pill pill-next-aux'>{next_top5[2]:02d}</span></div></td>"
        f"<td class='col-wyn'><span class='badge b-next'>TYP</span></td>"
        f"<td class='col-odst'>{next_odst_html}</td>"
        f"<td class='col-45'><span class='n45-next'>{next_top5[3]:02d}</span><span class='sep'>|</span><span class='n45-next'>{next_top5[4]:02d}</span></td>"
        f"</tr>"
    ]

    for idx in range(total_n - 1, -1, -1):
        r = slice_rows[idx]
        t5 = r["top5"]
        fl = r["flags"]

        if r["hit_33"]:
            r_cls, w_html = "row-cyan", "<span class='badge b-cyan'>3/3&#9733;</span>"
        elif r["hit_22"]:
            r_cls, w_html = "row-red", "<span class='badge b-red'>2/2</span>"
        elif r["is_warn"]:
            r_cls = "row-yellow"
            if r["hit_2p3"]:
                w_html = f"<span class='badge b-green-dim'>2/3</span><div class='sub-pair'>{r['c2']}/2</div>"
            elif r["c2"] == 1:
                w_html = "<span class='wyn-part'>1/2</span>"
            else:
                w_html = "<span class='wyn-yellow'>0/2</span>"
        elif r["hit_2p3"]:
            r_cls = "row-green"
            w_html = f"<span class='badge b-green'>2/3</span><div class='sub-pair'>{r['c2']}/2</div>"
        elif r["c2"] == 1:
            r_cls, w_html = "row-norm", "<span class='wyn-part'>1/2</span>"
        else:
            r_cls, w_html = "row-norm", "<span class='wyn-dim'>0/2</span>"

        c1 = "pill-hit-tr-full" if r["hit_22"] else ("pill-hit-tr-part" if fl[0] else "pill-miss-tr")
        c2 = "pill-hit-tr-full" if r["hit_22"] else ("pill-hit-tr-part" if fl[1] else "pill-miss-tr")
        c3 = "pill-hit-aux" if fl[2] else "pill-miss-aux"

        if r["hit_22"]:
            odst_html = "<span class='odst-traf'>TRAF</span>"
        elif r["is_warn"]:
            odst_html = f"<span class='odst-yellow'>&#9888;{r['gap_22']}</span>"
        else:
            odst_html = f"<span class='odst-num'>{r['gap_22']}</span>"

        n45_html = (
            "<span class='n45-dim'>--|--</span>"
            if t5[3] == 0
            else f"<span class='{'n45-hit' if fl[3] else 'n45-dim'}'>{t5[3]:02d}</span><span class='sep'>|</span><span class='{'n45-hit' if fl[4] else 'n45-dim'}'>{t5[4]:02d}</span>"
        )

        rows_html.append(
            f"<tr class='{r_cls}'>"
            f"<td class='col-los'><div class='los-id'>{r['target_id']}</div>"
            f"<div class='los-tm'>{r['target_time']} <span class='meta-chip'>{r['meta_tag']}</span></div></td>"
            f"<td class='col-tri'><div class='tri-wrap'>"
            f"<span class='pair-grp'><span class='pill {c1}'>{t5[0]:02d}</span>"
            f"<span class='pill {c2}'>{t5[1]:02d}</span></span>"
            f"<span class='pill {c3}'>{t5[2]:02d}</span></div></td>"
            f"<td class='col-wyn'>{w_html}</td>"
            f"<td class='col-odst'>{odst_html}</td>"
            f"<td class='col-45'>{n45_html}</td>"
            f"</tr>"
        )

        if idx > 0 and slice_rows[idx - 1]["session_id"] != r["session_id"]:
            prev_tm = slice_rows[idx - 1]["target_time"]
            rows_html.append(
                f"<tr class='row-night'><td colspan='5'>&#127769; PRZERWA NOCNA ({prev_tm} &#10140; {r['target_time']})</td></tr>"
            )

    rows_html.append("<tr class='spacer-row'><td colspan='5'></td></tr>")

    summary_html = (
        f"<b>{model_name}</b> • Ost. <b>{total_n}</b> gier OOS (wyłącznie przyszłe T+1): "
        f"<b class='hl-red'>2/2: {cnt_22}/{total_n} ({cnt_22/total_n*100:.2f}%)</b>, "
        f"min.1/2: <b>{cnt_min1/total_n*100:.1f}%</b>, <b class='hl-cyan'>3/3: {cnt_33}x</b> &bull; "
        f"Odst. 2/2: <b class='{'hl-yellow' if akt_warn else ''}'>akt. {akt_gap}</b> / max <b>{max_gap_slice}</b> &bull; "
        f"Bilans ({stake:.0f} zł): <b class='{net_cls}'>{slice_net:+.0f} zł ({slice_roi:+.1f}%)</b>"
    )

    full_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
            * {{ box-sizing: border-box; }}
            body {{ margin: 0; padding: 0; background-color: #0e1117; color: #e6edf3; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
            .app-frame {{ max-width: 740px; margin: 0 auto; padding: 2px; }}
            .summary-card {{ background-color: #111622; border: 1px solid #242c3d; border-radius: 10px; padding: 9px 12px; margin-bottom: 8px; font-size: 12.5px; line-height: 1.5; color: #b8c2d1; }}
            .summary-card b {{ color: #f8fafc; }}
            .hl-red {{ color: #f87171; }} .hl-green {{ color: #4ade80; }} .hl-yellow {{ color: #facc15; }} .hl-cyan {{ color: #22d3ee; }}
            .heatmap-card {{ background-color: #111622; border: 1px solid #242c3d; border-radius: 10px; padding: 10px; margin-bottom: 8px; }}
            .legend {{ display: flex; flex-wrap: wrap; gap: 11px; font-size: 11px; color: #cbd5e1; margin-bottom: 8px; }}
            .leg-item {{ display: inline-flex; align-items: center; gap: 5px; }}
            .leg-box {{ width: 10px; height: 10px; border-radius: 2px; display: inline-block; }}
            .grid {{ display: grid; grid-template-columns: repeat({cols_per_row}, minmax(0, 1fr)); gap: 3px; }}
            .tile {{ height: 16px; border-radius: 2px; background-color: #1f2738; }}
            .t-miss {{ background-color: #1f2738; }}
            .t-cyan {{ background-color: #22d3ee; box-shadow: 0 0 5px rgba(34,211,238,0.65); }}
            .t-red {{ background-color: #ef4444; box-shadow: 0 0 5px rgba(239,68,68,0.65); }}
            .t-yellow {{ background-color: #facc15; box-shadow: 0 0 4px rgba(250,204,21,0.55); }}
            .t-green {{ background-color: #16a34a; opacity: 0.78; }}

            .tbl-wrap {{ background-color: #0e121b; border: 1px solid #242c3d; border-radius: 10px; overflow-y: auto; max-height: 640px; }}
            table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
            thead {{ position: sticky; top: 0; z-index: 10; background-color: #141926; border-bottom: 1px solid #2d3648; }}
            th {{ padding: 8px 2px; font-size: 11px; font-weight: 700; color: #facc15; text-align: center; }}
            th.th-los {{ width: 26%; text-align: left; padding-left: 8px; }}
            th.th-tri {{ width: 33%; }}
            th.th-wyn {{ width: 13%; }}
            th.th-odst {{ width: 14%; }}
            th.th-45 {{ width: 14%; }}

            tbody tr {{ border-bottom: 1px solid #1b2130; }}
            tr.spacer-row td {{ height: 74px; border: none; background: transparent; }}
            td {{ padding: 6px 2px; text-align: center; vertical-align: middle; }}
            td.col-los {{ text-align: left; padding-left: 7px; }}
            .los-id {{ font-size: 11.5px; font-weight: 700; color: #f1f5f9; line-height: 1.15; }}
            .los-tm {{ font-size: 10px; color: #7c8798; line-height: 1.25; white-space: nowrap; }}
            .meta-chip {{ background: #222940; color: #93c5fd; font-size: 9px; padding: 0 3px; border-radius: 3px; font-weight: 700; }}

            tr.row-norm {{ background-color: #0f131d; }}
            tr.row-next {{ background: linear-gradient(90deg, rgba(0,170,255,0.18) 0%, rgba(17,24,39,0.95) 100%); border-left: 3px solid #00aaff; border-bottom: 1px solid #2b456b; }}
            tr.row-cyan {{ background: linear-gradient(90deg, rgba(6,182,212,0.34) 0%, rgba(14,74,95,0.18) 100%); border-left: 3px solid #22d3ee; }}
            tr.row-red {{ background: linear-gradient(90deg, rgba(220,38,38,0.40) 0%, rgba(100,20,24,0.22) 100%); border-left: 3px solid #ef4444; }}
            tr.row-yellow {{ background: linear-gradient(90deg, rgba(202,138,4,0.34) 0%, rgba(113,63,18,0.18) 100%); border-left: 3px solid #facc15; }}
            tr.row-green {{ background: linear-gradient(90deg, rgba(22,101,52,0.28) 0%, rgba(14,48,32,0.15) 100%); border-left: 3px solid #16a34a; }}
            tr.row-night td {{ background-color: #1c1630; color: #c4b5fd; font-size: 10.5px; font-weight: 600; padding: 4px 6px; }}

            .tri-wrap {{ display: inline-flex; align-items: center; justify-content: center; gap: 4px; }}
            .pair-grp {{ display: inline-flex; gap: 3px; padding-right: 5px; border-right: 1px dashed #475569; }}
            .pill {{ display: inline-flex; align-items: center; justify-content: center; min-width: 27px; height: 22px; padding: 0 3px; border-radius: 5px; font-size: 11.5px; font-weight: 700; font-variant-numeric: tabular-nums; }}
            .pill-miss-tr {{ background-color: #1e273b; border: 1.5px solid #475569; color: #cbd5e1; font-weight: 600; }}
            .pill-miss-aux {{ background-color: #141925; border: 1px dashed #2b3447; color: #64748b; font-weight: 500; }}
            .pill-hit-tr-full {{ background-color: #15803d; border: 1.5px solid #fde047; color: #ffffff; box-shadow: 0 0 6px rgba(74,222,128,0.55); }}
            .pill-hit-tr-part {{ background-color: #14532d; border: 1.5px solid #4ade80; color: #dcfce7; }}
            .pill-hit-aux {{ background-color: #0e7490; border: 1px solid #22d3ee; color: #ecfeff; }}
            .pill-next-tr {{ background-color: #0284c7; border: 1.5px solid #7dd3fc; color: #ffffff; }}
            .pill-next-aux {{ background-color: #1e293b; border: 1.5px dashed #64748b; color: #94a3b8; }}

            .badge {{ display: inline-block; padding: 2px 6px; border-radius: 5px; font-size: 10.5px; font-weight: 800; line-height: 1.2; }}
            .b-cyan {{ background-color: #22d3ee; color: #042029; }}
            .b-red {{ background-color: #ef4444; color: #ffffff; }}
            .b-green {{ background-color: #16a34a; color: #ecfdf5; }}
            .b-green-dim {{ background-color: #166534; color: #bbf7d0; font-size: 10px; }}
            .b-next {{ background-color: #0284c7; color: #ffffff; font-size: 10px; }}
            .wyn-dim {{ color: #64748b; font-size: 11.5px; font-weight: 500; }}
            .wyn-part {{ color: #86efac; font-size: 11.5px; font-weight: 600; }}
            .wyn-yellow {{ color: #fde047; font-size: 11.5px; font-weight: 700; }}
            .sub-pair {{ font-size: 9px; color: #cbd5e1; line-height: 1.1; margin-top: 1px; }}

            .odst-traf {{ color: #4ade80; font-size: 11px; font-weight: 800; }}
            .odst-yellow {{ color: #facc15; font-size: 12px; font-weight: 800; }}
            .odst-num {{ color: #94a3b8; font-size: 12px; font-weight: 600; }}
            .odst-next {{ color: #38bdf8; font-size: 10px; font-weight: 800; line-height: 1.1; }}
            .odst-next-sub {{ color: #94a3b8; font-size: 9.5px; line-height: 1.1; }}
            .odst-next-warn {{ color: #facc15; font-size: 9.5px; font-weight: 800; line-height: 1.1; }}

            .col-45 {{ font-size: 11px; font-variant-numeric: tabular-nums; white-space: nowrap; }}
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
                    <span class="leg-item"><span class="leg-box" style="background:#facc15;"></span>Odst. 2/2 &gt;{alert_22}</span>
                    <span class="leg-item"><span class="leg-box" style="background:#16a34a; opacity:0.8;"></span>Poboczne 2/3</span>
                </div>
                <div class="grid">{''.join(tiles_html)}</div>
            </div>
            <div class="tbl-wrap">
                <table>
                    <thead>
                        <tr>
                            <th class="th-los">Los. / Wybór OOS</th>
                            <th class="th-tri">Dwójka | #3</th>
                            <th class="th-wyn">Wyn.</th>
                            <th class="th-odst">Odst.2</th>
                            <th class="th-45">#4|5</th>
                        </tr>
                    </thead>
                    <tbody>{''.join(rows_html)}</tbody>
                </table>
            </div>
        </div>
    </body>
    </html>
    """
    n_grid_rows = (total_n + cols_per_row - 1) // cols_per_row
    components.html(full_html, height=84 + 54 + n_grid_rows * 19 + 665, scrolling=False)


# =====================================================================
# POBRANIE DANYCH I URUCHOMIENIE PEŁNEGO TESTU V22 OOS (1500 LOSOWAŃ)
# =====================================================================
hdr_l, hdr_r = st.columns([0.75, 0.25], vertical_alignment="center")
with hdr_r:
    if st.button("🔄 Odśwież dane (1500)", use_container_width=True, type="primary", key="btn_top_refresh"):
        st.cache_data.clear()
        st.rerun()

df, status_msg = fetch_keno_full_history(target_draws=1500)

with hdr_l:
    st.markdown("### 🧠 Keno V22 — Uczciwy Test Out-of-Sample (1500 losowań)")
    st.caption(status_msg)

if df.empty or len(df) < 60:
    st.error(status_msg if df.empty else f"Za mało losowań ({len(df)}) do pełnego testu V22.")
    st.stop()

last_draw = df.iloc[-1]
last_draw_id = int(last_draw["nr_int"])
target_draw_id = last_draw_id + 1
next_dt, target_time_label, is_night_pause = compute_next_draw_datetime(
    last_draw["draw_date"], last_draw["draw_time"]
)
target_time_short = next_dt.strftime("%H:%M") if next_dt is not None else "--:--"

# Uruchomienie całego silnika V22 (cachowane po zawartości 1500 losowań)
suite = run_full_v22_oos_suite(
    draw_ids=tuple(df["draw_id"].tolist()),
    draw_dates=tuple(df["draw_date"].tolist()),
    draw_times=tuple(df["draw_time"].tolist()),
    numbers_tuple=tuple(tuple(x) for x in df["numbers_list"].tolist()),
    session_ids=tuple(int(x) for x in df["session_id"].tolist()),
)

# Pasek szybkich opcji (tylko tryb selektora i stawka)
cfg_c1, cfg_c2 = st.columns([1.4, 0.6], vertical_alignment="center")
with cfg_c1:
    selector_mode = st.radio(
        "Wariant Super-Selektora V22:",
        options=["orig", "both22"],
        index=0,
        horizontal=True,
        format_func=lambda m: (
            "🧠 V22 Oryginalny (min. 1/2 + 2/2 + ost. 4 gry)"
            if m == "orig"
            else "🎯 V22 Pod Dublety 2/2 (priorytet pełnych 2z2)"
        ),
        key="v22_selector_mode",
    )
with cfg_c2:
    stake_pln = float(
        st.number_input("Stawka (zł):", min_value=2.0, max_value=20.0, value=2.0, step=2.0)
    )

active_log_key = "v22_orig" if selector_mode == "orig" else "v22_22"
active_best_w = suite["live_best_w_orig"] if selector_mode == "orig" else suite["live_best_w_22"]
active_summaries = suite["live_summaries_orig"] if selector_mode == "orig" else suite["live_summaries_22"]

ranked_live_windows = sorted(V22_WINDOWS, key=lambda w: active_summaries[w]["power"], reverse=True)
first_win = ranked_live_windows[0]
second_win = ranked_live_windows[1]
w1_info = active_summaries[first_win]
w2_info = active_summaries[second_win]

# Podsumowanie OOS aktywnego selektora i kontroli losowej
oos_active = summarize_oos_log(suite["oos_logs"][active_log_key], stake_pln)
oos_orig = summarize_oos_log(suite["oos_logs"]["v22_orig"], stake_pln)
oos_22 = summarize_oos_log(suite["oos_logs"]["v22_22"], stake_pln)
oos_rand = summarize_oos_log(suite["oos_logs"]["random"], stake_pln)

# =====================================================================
# 4 PRZEJRZYSTE ZAKŁADKI
# =====================================================================
tab_live, tab_oos_map, tab_bench, tab_classic = st.tabs([
    "🧠 1. Werdykt V22 (Live + Tabela nr 2)",
    "🔥 2. Mapa i Tabela OOS (1500)",
    "📊 3. Test 1500 vs Losowe (Bilans)",
    "📋 4. Ranking 20 + Tabele ⬜🔴 i 🟦",
])

# ---------------------------------------------------------------------
# ZAKŁADKA 1: HERO V22 + PRAWDZIWE STATYSTYKI OOS + CZYTELNA TABELA NR 2
# ---------------------------------------------------------------------
with tab_live:
    main_b1, main_b2, cand_b3 = w1_info["b1"], w1_info["b2"], w1_info["b3"]
    c3_win_cnt = len(suite["consensus_ball_windows"].get(cand_b3, []))
    c3_slot_pct = w1_info["s3_h10"] * 10
    c3_score = w1_info["b3_score"]
    is_3rd_strong = (w1_info["s3_h10"] >= 4 and c3_score >= 60.0 and c3_win_cnt >= 3) or (w1_info["s3_h10"] >= 5)

    if is_3rd_strong:
        third_html = (
            f"<div class='third-box third-strong'>"
            f"<div><div class='t-title-g'>&#10133; 3. LICZBA DODATKOWA (SILNA):</div>"
            f"<div class='t-sub'>Typ #{w1_info['s3']+1} ({w1_info['s3_h10']}/10 = {c3_slot_pct}%) | {c3_win_cnt}/8 okien | {c3_score:.1f} pkt</div></div>"
            f"<span class='ball-3-g'>{cand_b3:02d}</span></div>"
        )
    else:
        third_html = (
            f"<div class='third-box third-weak'>"
            f"<div><div class='t-title-y'>&#9888; 3. LICZBA REZERWOWA (OSTROŻNIE):</div>"
            f"<div class='t-sub'>Typ #{w1_info['s3']+1} ({w1_info['s3_h10']}/10 = {c3_slot_pct}%, {c3_win_cnt}/8 okien)</div></div>"
            f"<span class='ball-3-w'>{cand_b3:02d}</span></div>"
        )

    sorted_cons = sorted(
        suite["consensus_ball_windows"].items(),
        key=lambda x: (len(x[1]), suite["consensus_ball_scores"][x[0]]),
        reverse=True,
    )
    cons_html = " &nbsp;|&nbsp; ".join(f"<b>{b:02d}</b> ({len(wl)}/8)" for b, wl in sorted_cons[:5])

    target_ms = int(next_dt.timestamp() * 1000) if next_dt is not None else 0
    g2_oos = oos_active["gap_22"]
    diff_pp = oos_active["pct_22"] - PROB_2_2_T1

    hero_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <style>
            * {{ box-sizing: border-box; }}
            body {{ margin: 0; padding: 0; background-color: #0e1117; color: #e6edf3; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
            .hero {{
                background: linear-gradient(135deg, rgba(14,48,35,0.98) 0%, rgba(10,22,28,0.99) 100%);
                border: 2.5px solid #ffd166;
                border-radius: 14px;
                padding: 14px 16px;
            }}
            .top-banner {{
                display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px;
                background: rgba(0,0,0,0.48); border: 1.5px solid #00e676; border-radius: 9px;
                padding: 8px 12px; margin-bottom: 12px;
            }}
            .t-left {{ font-size: 14px; font-weight: 800; color: #00e676; }}
            .id-pill {{ background: #e63946; color: #fff; padding: 2px 9px; border-radius: 6px; font-size: 15px; font-weight: 900; }}
            .timer {{ background: #141c2c; border: 1px solid #334155; padding: 3px 10px; border-radius: 7px; font-size: 13px; font-weight: 800; color: #38bdf8; font-variant-numeric: tabular-nums; }}
            .timer-w {{ color: #facc15; border-color: #ca8a04; }}
            .timer-u {{ color: #f87171; border-color: #dc2626; }}

            .balls-row {{ display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 12px; }}
            .main-box {{
                display: inline-flex; align-items: center; gap: 10px; flex-wrap: wrap;
                background: rgba(0,0,0,0.58); border: 2.5px solid #ffd166; border-radius: 11px; padding: 9px 14px;
            }}
            .m-title {{ font-size: 13px; color: #ffd166; font-weight: 900; }}
            .m-sub {{ font-size: 11px; color: #cbd5e1; margin-top: 2px; }}
            .ball-main {{ font-size: 28px; font-weight: 900; color: #fff; background: #e63946; padding: 3px 13px; border-radius: 8px; border: 2px solid #ffd166; }}

            .third-box {{ display: inline-flex; align-items: center; gap: 10px; border-radius: 10px; padding: 8px 13px; }}
            .third-strong {{ background: rgba(0,230,118,0.16); border: 2px solid #00e676; }}
            .third-weak {{ background: rgba(255,255,255,0.05); border: 1.5px dashed #8a94a6; }}
            .t-title-g {{ font-size: 12px; color: #00e676; font-weight: 900; }}
            .t-title-y {{ font-size: 12px; color: #ffd166; font-weight: 800; }}
            .t-sub {{ font-size: 10.5px; color: #b8c2d1; }}
            .ball-3-g {{ font-size: 24px; font-weight: 900; color: #fff; background: #0077b6; padding: 2px 11px; border-radius: 7px; border: 2px solid #00e676; }}
            .ball-3-w {{ font-size: 20px; font-weight: 800; color: #d0d7de; background: #2b3548; padding: 2px 9px; border-radius: 6px; border: 1px solid #8a94a6; }}

            .oos-strip {{
                display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px;
                margin-bottom: 10px;
            }}
            @media (max-width: 600px) {{ .oos-strip {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
            .oos-card {{ background: rgba(11,17,29,0.88); border: 1px solid #2b384e; border-radius: 8px; padding: 7px 9px; }}
            .oc-lbl {{ font-size: 10px; color: #94a3b8; }}
            .oc-val {{ font-size: 15px; font-weight: 800; color: #f8fafc; margin-top: 1px; }}
            .oc-sub {{ font-size: 10px; color: #7c8798; margin-top: 1px; }}
            .c-g {{ color: #4ade80; }} .c-r {{ color: #f87171; }} .c-y {{ color: #facc15; }}

            .foot-row {{ display: flex; flex-wrap: wrap; justify-content: space-between; gap: 8px; font-size: 12px; color: #d8e0eb; padding-top: 8px; border-top: 1px solid rgba(255,255,255,0.14); }}
        </style>
    </head>
    <body>
        <div class="hero">
            <div class="top-banner">
                <div class="t-left">
                    🎯 OBSTAWIASZ NA: <span class="id-pill">#{target_draw_id} ({target_time_label})</span>
                    &nbsp; <span style="color:#ffd166; font-size:12px;">🏆 Okno {first_win} • Typ #{w1_info['s1']+1} + Typ #{w1_info['s2']+1}</span>
                </div>
                <div id="v22_cd" class="timer">&#9201; --:--</div>
            </div>

            <div class="balls-row">
                <div class="main-box">
                    <div>
                        <div class="m-title">👑 2 GŁÓWNE LICZBY V22 NA #{target_draw_id}:</div>
                        <div class="m-sub">
                            Typ #{w1_info['s1']+1} ({w1_info['s1_h10']}/10) + Typ #{w1_info['s2']+1} ({w1_info['s2_h10']}/10) |
                            W ost. 10g: min.1/2 = <b>{w1_info['pair_any_10']}/10</b>, 2/2 = <b>{w1_info['pair_both_10']}x</b>
                        </div>
                    </div>
                    <span class="ball-main">{main_b1:02d}</span>
                    <span class="ball-main">{main_b2:02d}</span>
                </div>
                {third_html}
            </div>

            <div class="oos-strip">
                <div class="oos-card">
                    <div class="oc-lbl">Prawdziwe 2/2 OOS ({oos_active['trials']} gier)</div>
                    <div class="oc-val {'c-g' if diff_pp >= 0 else 'c-r'}">{oos_active['pct_22']:.2f}% ({oos_active['hits_22']}x)</div>
                    <div class="oc-sub">{diff_pp:+.2f} pp vs losowe ({PROB_2_2_T1:.2f}%) • z={oos_active['z_22']:+.2f}</div>
                </div>
                <div class="oos-card">
                    <div class="oc-lbl">Prawdziwe min. 1/2 OOS</div>
                    <div class="oc-val">{oos_active['pct_min1']:.1f}%</div>
                    <div class="oc-sub">Losowo: {PROB_MIN1_2_T1:.1f}% • 3/3: {oos_active['pct_33']:.2f}%</div>
                </div>
                <div class="oos-card">
                    <div class="oc-lbl">Odstęp 2/2 OOS (pudła)</div>
                    <div class="oc-val {'c-y' if g2_oos['current_gap'] > 12 else ''}">akt. {g2_oos['current_gap']} / max {g2_oos['max_gap']}</div>
                    <div class="oc-sub">Serie &le;10 los.: {g2_oos['pct_within_10']:.1f}% (los. {PROB_2_2_IN_10:.1f}%)</div>
                </div>
                <div class="oos-card">
                    <div class="oc-lbl">Bilans 2/2 OOS ({stake_pln:.0f} zł)</div>
                    <div class="oc-val {'c-g' if oos_active['net2'] >= 0 else 'c-r'}">{oos_active['net2']:+.0f} zł ({oos_active['roi2']:+.1f}%)</div>
                    <div class="oc-sub">Kontrola Random: {oos_rand['net2']:+.0f} zł ({oos_rand['roi2']:+.1f}%)</div>
                </div>
            </div>

            <div class="foot-row">
                <div>🥈 <b>2. miejsce (Okno {second_win}):</b> <b style="color:#00e676;">{w2_info['b1']:02d}, {w2_info['b2']:02d}</b> (+{w2_info['b3']:02d})</div>
                <div>🔥 <b>Zgodność 8 okien (5–15):</b> <span style="color:#ffd166;">{cons_html}</span></div>
            </div>
        </div>
        <script>
            const targetMs = {target_ms};
            const isNight = {'true' if is_night_pause else 'false'};
            const el = document.getElementById("v22_cd");
            function tick() {{
                if (!targetMs) return;
                const diff = targetMs - Date.now();
                el.className = "timer";
                if (diff > 0) {{
                    const s = Math.floor(diff / 1000);
                    const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
                    const mm = String(m).padStart(2, "0"), ss = String(r).padStart(2, "0");
                    if (isNight || h > 0) el.textContent = "🌙 " + h + "h " + mm + "m do 06:30";
                    else {{
                        el.textContent = "⏱️ " + mm + ":" + ss;
                        if (s <= 25) el.classList.add("timer-u");
                        else if (s <= 60) el.classList.add("timer-w");
                    }}
                }} else {{
                    el.textContent = "🔄 Wynik gotowy — Odśwież";
                    el.classList.add("timer-w");
                }}
            }}
            tick();
            setInterval(tick, 1000);
        </script>
    </body>
    </html>
    """
    components.html(hero_html, height=340, scrolling=False)

    # --- CZYTELNA TABELA NR 2 W STYLU V22 (Z WIERSZEM W GRZE NA GÓRZE) ---
    c_t2_1, c_t2_2, c_t2_3 = st.columns([1.2, 0.85, 0.45], vertical_alignment="bottom")
    with c_t2_1:
        detail_win = st.radio(
            f"⚙️ Okno dla Tabeli nr 2 (domyślnie 🥇 Okno {first_win}):",
            options=V22_WINDOWS,
            index=V22_WINDOWS.index(first_win),
            horizontal=True,
            key="v22_tab1_detail_win",
        )
    with c_t2_2:
        detail_bt = st.radio(
            "Wiersze historii:",
            options=[10, 15, 20, 30],
            index=0,
            horizontal=True,
            key="v22_tab1_detail_bt",
        )
    with c_t2_3:
        if st.button("🔄 Odśwież", use_container_width=True, key="btn_ref_tab1"):
            st.cache_data.clear()
            st.rerun()

    det_info = active_summaries[detail_win]
    det_wi = det_info["wi"]
    sel_s1, sel_s2, sel_s3 = det_info["s1"], det_info["s2"], det_info["s3"]
    latest_idx = suite["n"] - 1

    # Budowa wierszy Tabeli nr 2
    bt_rows_html = []
    # Wiersz 0: AKTYWNY TYP NA PRZYSZŁE LOSOWANIE
    g1_b = int(suite["top8_balls"][det_wi, latest_idx, sel_s1])
    g2_b = int(suite["top8_balls"][det_wi, latest_idx, sel_s2])
    g3_b = int(suite["top8_balls"][det_wi, latest_idx, sel_s3])
    g1_m = int(suite["top5_mcol"][det_wi, latest_idx, sel_s1])
    g2_m = int(suite["top5_mcol"][det_wi, latest_idx, sel_s2])

    live_cells = []
    for s_i in range(5):
        bv = int(suite["top8_balls"][det_wi, latest_idx, s_i])
        kp = int(suite["top5_pos"][det_wi, latest_idx, s_i])
        bm = int(suite["top5_mcol"][det_wi, latest_idx, s_i])
        if s_i in (sel_s1, sel_s2):
            box = (
                f"<div style='display:inline-flex;flex-direction:column;align-items:center;justify-content:center;"
                f"width:64px;height:40px;border:2.5px solid #ffd166;border-radius:7px;background:#e63946;color:#fff;font-weight:900;'>"
                f"<span style='font-size:15px;line-height:15px;'>🎯{bv:02d}</span>"
                f"<span style='font-size:9px;color:#ffd166;line-height:10px;'>P{kp:02d}|M.{bm:02d}</span></div>"
            )
        elif s_i == sel_s3:
            box = (
                f"<div style='display:inline-flex;flex-direction:column;align-items:center;justify-content:center;"
                f"width:62px;height:40px;border:2px dashed #00e676;border-radius:7px;background:#0077b6;color:#fff;font-weight:800;'>"
                f"<span style='font-size:14px;line-height:14px;'>+{bv:02d}</span>"
                f"<span style='font-size:9px;color:#b9f6ca;line-height:10px;'>P{kp:02d}|M.{bm:02d}</span></div>"
            )
        else:
            box = (
                f"<div style='display:inline-flex;flex-direction:column;align-items:center;justify-content:center;"
                f"width:58px;height:38px;border:1px solid #3c4252;border-radius:6px;background:#1c202b;'>"
                f"<span style='font-size:13px;color:#d0d7de;line-height:13px;'>{bv:02d}</span>"
                f"<span style='font-size:9px;color:#8a94a6;line-height:10px;'>P{kp:02d}|M.{bm:02d}</span></div>"
            )
        live_cells.append(f"<td style='padding:5px 3px;text-align:center;border-right:1px solid #333945;'>{box}</td>")

    live_pair_html = (
        f"<span style='padding:3px 7px;border:2px solid #ffd166;border-radius:6px;background:#e63946;color:#fff;font-weight:900;font-size:13px;'>{g1_b:02d}(M.{g1_m})</span> "
        f"<span style='padding:3px 7px;border:2px solid #ffd166;border-radius:6px;background:#e63946;color:#fff;font-weight:900;font-size:13px;'>{g2_b:02d}(M.{g2_m})</span> "
        f"<span style='padding:2px 5px;border:1.5px dashed #00e676;border-radius:5px;background:#0077b6;color:#fff;font-weight:bold;font-size:11px;'>+{g3_b:02d}</span>"
    )
    bt_rows_html.append(f"""
    <tr style='background: linear-gradient(90deg, rgba(255,209,102,0.22) 0%, rgba(0,230,118,0.16) 100%); border-top:2px solid #ffd166; border-bottom:3px solid #ffd166;'>
        <td style='padding:7px;color:#ffd166;font-weight:900;white-space:nowrap;font-size:11.5px;'>🔥 #{last_draw_id}<br><span style='font-size:10px;color:#fff;'>({last_draw['draw_time']} — TERAZ)</span></td>
        <td style='padding:7px;font-weight:900;color:#00e676;white-space:nowrap;font-size:12px;border-right:2px solid #ffd166;'>🎯 #{target_draw_id}<br><span style='font-size:10px;color:#ffd166;'>({target_time_short})</span></td>
        <td style='padding:7px;text-align:center;white-space:nowrap;border-right:2px solid #ffd166;'>{live_pair_html}</td>
        {''.join(live_cells)}
        <td style='padding:7px;text-align:center;font-weight:900;font-size:11.5px;color:#ffd166;border-left:2px solid #ffd166;'>⏳ W GRZE</td>
        <td style='padding:7px;text-align:center;font-weight:900;font-size:11.5px;color:#00e676;'>T+1</td>
    </tr>
    """)

    # Historia ostatnich detail_bt poprawnych (nieprzerwanych nocą) losowań
    valid_t = suite["valid_t"]
    recent_vt = valid_t[-detail_bt:]
    slot_hits_vis = {s: 0 for s in range(5)}
    all_ids = df["draw_id"].tolist()
    all_times = df["draw_time"].tolist()
    all_sets = df["numbers_set"].tolist()

    for step_t in reversed(recent_vt):
        nxt_s = all_sets[step_t + 1]
        p1_b = int(suite["top8_balls"][det_wi, step_t, sel_s1])
        p2_b = int(suite["top8_balls"][det_wi, step_t, sel_s2])
        p1_m = int(suite["top5_mcol"][det_wi, step_t, sel_s1])
        p2_m = int(suite["top5_mcol"][det_wi, step_t, sel_s2])
        p1_h = p1_b in nxt_s
        p2_h = p2_b in nxt_s

        s_cells = []
        for s_i in range(5):
            bv = int(suite["top8_balls"][det_wi, step_t, s_i])
            kp = int(suite["top5_pos"][det_wi, step_t, s_i])
            bm = int(suite["top5_mcol"][det_wi, step_t, s_i])
            is_h = bv in nxt_s
            is_sel = s_i in (sel_s1, sel_s2)
            bg_t = "background-color:rgba(255,209,102,0.06);" if is_sel else ""
            if is_h:
                slot_hits_vis[s_i] += 1
                bc = "#ffd166" if is_sel else "#00e676"
                box = (
                    f"<div style='display:inline-flex;flex-direction:column;align-items:center;justify-content:center;"
                    f"width:58px;height:35px;border:2px solid {bc};border-radius:6px;background:rgba(0,230,118,0.28);color:#fff;font-weight:bold;'>"
                    f"<span style='font-size:13.5px;line-height:13.5px;'>{bv:02d}</span>"
                    f"<span style='font-size:9px;color:#b9f6ca;line-height:10px;'>P{kp:02d}|M.{bm:02d}</span></div>"
                )
            else:
                box = (
                    f"<div style='display:inline-flex;flex-direction:column;align-items:center;justify-content:center;"
                    f"width:58px;height:35px;border:1px solid #2b303c;border-radius:6px;background:#151821;'>"
                    f"<span style='font-size:12.5px;color:#a8b0c0;line-height:13px;'>{bv:02d}</span>"
                    f"<span style='font-size:9px;color:#6c7385;line-height:10px;'>P{kp:02d}|M.{bm:02d}</span></div>"
                )
            s_cells.append(f"<td style='padding:4px 3px;text-align:center;border-right:1px solid #232731;{bg_t}'>{box}</td>")

        both_hit = p1_h and p2_h
        g1_tag = f"<span style='padding:2px 5px;border:1.5px solid #ffd166;border-radius:4px;background:rgba(255,209,102,0.3);color:#fff;font-weight:bold;'>{p1_b:02d}(M.{p1_m})🟩</span>" if p1_h else f"<span style='color:#9da3af;'>{p1_b:02d}(M.{p1_m})</span>"
        g2_tag = f"<span style='padding:2px 5px;border:1.5px solid #00e676;border-radius:4px;background:rgba(0,230,118,0.28);color:#fff;font-weight:bold;'>{p2_b:02d}(M.{p2_m})🟩</span>" if p2_h else f"<span style='color:#9da3af;'>{p2_b:02d}(M.{p2_m})</span>"
        pair_bg = "background:rgba(239,68,68,0.25);" if both_hit else ""
        dbl_tag = " <span style='background:#ef4444;color:#fff;font-size:10px;font-weight:900;padding:1px 4px;border-radius:4px;'>2/2</span>" if both_hit else ""

        h5_cnt = sum(1 for s in range(5) if int(suite["top8_balls"][det_wi, step_t, s]) in nxt_s)
        h8_cnt = sum(1 for s in range(8) if int(suite["top8_balls"][det_wi, step_t, s]) in nxt_s)
        h5_col = "#00e676" if h5_cnt >= 2 else ("#ffd166" if h5_cnt == 1 else "#6c7385")

        bt_rows_html.append(f"""
        <tr style='border-bottom:1px solid #262a34;'>
            <td style='padding:5px 7px;color:#9da3af;white-space:nowrap;font-size:11px;'>#{all_ids[step_t]}<br><span style='font-size:9.5px;color:#6c7385;'>({all_times[step_t]})</span></td>
            <td style='padding:5px 7px;font-weight:bold;color:#fff;white-space:nowrap;font-size:11px;border-right:2px solid #333945;'>#{all_ids[step_t+1]}<br><span style='font-size:9.5px;color:#6c7385;'>({all_times[step_t+1]})</span></td>
            <td style='padding:5px 7px;text-align:center;white-space:nowrap;font-size:11px;border-right:2px solid #333945;{pair_bg}'>{g1_tag} {g2_tag}{dbl_tag}</td>
            {''.join(s_cells)}
            <td style='padding:5px 7px;text-align:center;font-weight:bold;font-size:12.5px;color:{h5_col};border-left:2px solid #333945;'>{h5_cnt}/5</td>
            <td style='padding:5px 7px;text-align:center;font-weight:bold;font-size:12.5px;color:#4da6ff;'>{h8_cnt}/8</td>
        </tr>
        """)

    bt_rows_html.append("<tr style='height:68px;'><td colspan='10'></td></tr>")

    col_hdrs = []
    n_rec = max(1, len(recent_vt))
    for s_i in range(5):
        hc = slot_hits_vis[s_i]
        if s_i in (sel_s1, sel_s2):
            col_hdrs.append(f"<th style='background:#4a3805;color:#ffd166;border-top:2px solid #ffd166;'>👑 TYP #{s_i+1}<br><span style='font-size:9.5px;color:#fff;'>({hc}/{n_rec}={hc/n_rec*100:.0f}%)</span></th>")
        elif s_i == sel_s3:
            col_hdrs.append(f"<th style='background:#083d25;color:#00e676;'>➕ TYP #{s_i+1}<br><span style='font-size:9.5px;color:#b9f6ca;'>({hc}/{n_rec})</span></th>")
        else:
            col_hdrs.append(f"<th style='color:#d0d7de;'>Typ #{s_i+1}<br><span style='font-size:9.5px;color:#8a94a6;'>({hc}/{n_rec})</span></th>")

    st.caption(
        f"⚠️ **Pamiętaj o różnicy:** poniższa Tabela nr 2 pokazuje wybrane *teraz* kolumny (`Typ #{sel_s1+1}+#{sel_s2+1}`) na ostatnich {n_rec} grach (widok diagnostyczny V22). "
        f"Prawdziwy wynik bez podglądania przyszłości widzisz w pasku **OOS** powyżej oraz w Zakładkach 2 i 3."
    )
    t2_html = f"""
    <!DOCTYPE html><html><head><meta charset="utf-8"><style>
        body {{ margin:0;padding:0;background:#0e1117;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }}
        .wrap {{ max-height:560px;overflow:auto;border:1.5px solid #ffd166;border-radius:10px; }}
        table {{ width:100%;border-collapse:collapse; }}
        thead {{ position:sticky;top:0;background:#161922;z-index:10;border-bottom:2px solid #333945; }}
        th {{ padding:7px 5px;text-align:center;color:#e6e6e6;font-size:11px;white-space:nowrap; }}
    </style></head><body><div class="wrap"><table>
        <thead><tr>
            <th style="text-align:left;">Z los.</th>
            <th style="text-align:left;border-right:2px solid #333945;">Do (T+1)</th>
            <th style="border-right:2px solid #333945;color:#ffd166;">👑 Para (#{sel_s1+1}+#{sel_s2+1})</th>
            {''.join(col_hdrs)}
            <th style="border-left:2px solid #333945;color:#00e676;">TOP 5</th>
            <th style="color:#4da6ff;">TOP 8</th>
        </tr></thead>
        <tbody>{''.join(bt_rows_html)}</tbody>
    </table></div></body></html>
    """
    components.html(t2_html, height=580, scrolling=False)

    # --- ZESTAWIENIE 8 OKIEN V22 (5..15) ---
    with st.expander("📊 Zestawienie wszystkich 8 okien V22 (5–15) na losowanie #" + str(target_draw_id), expanded=False):
        win_tbl_rows = []
        for r_i, w_val in enumerate(ranked_live_windows):
            wi_d = active_summaries[w_val]
            oos_w = summarize_oos_log(suite["oos_logs"][f"W{w_val}"], stake_pln)
            win_tbl_rows.append({
                "Miejsce": f"🥇 #{r_i+1}" if r_i == 0 else (f"🥈 #{r_i+1}" if r_i == 1 else f"#{r_i+1}"),
                "Okno": f"Okno {w_val}",
                "Wybrane kolumny": f"Typ #{wi_d['s1']+1} + Typ #{wi_d['s2']+1}",
                "Ost. 10g (1/2 | 2/2)": f"{wi_d['pair_any_10']}/10 | {wi_d['pair_both_10']}x",
                "Typ 2/2 (+#3)": f"{wi_d['b1']:02d}, {wi_d['b2']:02d} (+{wi_d['b3']:02d})",
                "OOS 1500 (#1+#2)": f"{oos_w['pct_22']:.2f}% ({oos_w['hits_22']}x)",
                "OOS Bilans 2L": f"{oos_w['net2']:+.0f} zł",
            })
        st.dataframe(pd.DataFrame(win_tbl_rows), hide_index=True, use_container_width=True)

# ---------------------------------------------------------------------
# ZAKŁADKA 2: MOBILNA MAPA I TABELA OOS (PRAWDZIWA HISTORIA V22)
# ---------------------------------------------------------------------
with tab_oos_map:
    m1, m2, m3, m4 = st.columns([1.2, 0.75, 0.75, 0.5], vertical_alignment="bottom")
    with m1:
        map_model_key = st.selectbox(
            "Model na mapie OOS (każdy krok oceniany w przód T+1):",
            options=["v22_orig", "v22_22"] + [f"W{w}" for w in V22_WINDOWS] + ["random"],
            index=0 if selector_mode == "orig" else 1,
            format_func=lambda k: (
                "🧠 V22 Super-Selektor (Oryginalny OOS)"
                if k == "v22_orig"
                else (
                    "🎯 V22 Super-Selektor (Tryb 2/2 OOS)"
                    if k == "v22_22"
                    else ("🎲 Kontrola Losowa (Random)" if k == "random" else f"📌 Stałe V22 Okno {k[1:]} (#1+#2)")
                )
            ),
            key="oos_map_model_sel",
        )
    with m2:
        alert_22_val = int(st.number_input("Żółty alert 2/2 (>):", min_value=4, max_value=40, value=12, step=1))
    with m3:
        n_games_map = st.selectbox(
            "Liczba gier:",
            options=[100, 200, 300, 500, 1500],
            index=2,
            format_func=lambda x: "Wszystkie" if x == 1500 else f"Ost. {x} gier",
        )
    with m4:
        if st.button("🔄", use_container_width=True, key="btn_ref_tab2", help="Odśwież dane"):
            st.cache_data.clear()
            st.rerun()

    # Wyznaczenie live typu dla wybranego modelu mapy
    if map_model_key == "v22_orig":
        bw = suite["live_best_w_orig"]
        bi = suite["live_summaries_orig"][bw]
        wi_m = bi["wi"]
        rem_m = [s for s in range(5) if s not in (bi["s1"], bi["s2"], bi["s3"])]
        live_t5_map = (bi["b1"], bi["b2"], bi["b3"], int(suite["top8_balls"][wi_m, -1, rem_m[0]]), int(suite["top8_balls"][wi_m, -1, rem_m[1]]))
        live_tag_map = f"O{bw} #{bi['s1']+1}+#{bi['s2']+1}"
        lbl_map = "V22 Super-Selektor (Oryginalny)"
    elif map_model_key == "v22_22":
        bw = suite["live_best_w_22"]
        bi = suite["live_summaries_22"][bw]
        wi_m = bi["wi"]
        rem_m = [s for s in range(5) if s not in (bi["s1"], bi["s2"], bi["s3"])]
        live_t5_map = (bi["b1"], bi["b2"], bi["b3"], int(suite["top8_balls"][wi_m, -1, rem_m[0]]), int(suite["top8_balls"][wi_m, -1, rem_m[1]]))
        live_tag_map = f"O{bw} #{bi['s1']+1}+#{bi['s2']+1}"
        lbl_map = "V22 Super-Selektor (Pod 2/2)"
    elif map_model_key == "random":
        r1, r2, r3 = deterministic_random_pair(last_draw_id)
        live_t5_map = (r1, r2, r3, 0, 0)
        live_tag_map = "Losowe"
        lbl_map = "Kontrola Losowa (Random)"
    else:
        w_num = int(map_model_key[1:])
        wi_m = V22_WINDOWS.index(w_num)
        live_t5_map = tuple(int(suite["top8_balls"][wi_m, -1, s]) for s in range(5))
        live_tag_map = f"O{w_num} #1+#2"
        lbl_map = f"Stałe V22 Okno {w_num}"

    render_oos_heatmap_and_table(
        log_list=suite["oos_logs"][map_model_key],
        model_name=lbl_map,
        next_top5=live_t5_map,
        next_meta_tag=live_tag_map,
        next_draw_id=target_draw_id,
        next_time_short=target_time_short,
        alert_22=alert_22_val,
        n_games=int(n_games_map),
        stake=stake_pln,
    )

# ---------------------------------------------------------------------
# ZAKŁADKA 3: UCZCIWY BENCHMARK 1500 LOSOWAŃ + KRZYWA KAPITAŁU VS RANDOM
# ---------------------------------------------------------------------
with tab_bench:
    st.subheader(f"📊 Uczciwy Test Out-of-Sample ({oos_orig['trials']} gier T+1, stawka {stake_pln:.0f} zł)")
    st.caption(
        f"Baza matematyczna Keno (20/70): **2/2 = {PROB_2_2_T1:.2f}%** | **min. 1/2 = {PROB_MIN1_2_T1:.2f}%** | "
        f"**3/3 = {PROB_3_3_T1:.2f}%** | **Serie ≤10 los. = {PROB_2_2_IN_10:.1f}%** | "
        f"Oczekiwane ROI przy wygranej 7× (14 zł za 2 zł): **-44,9%**. "
        f"Próg wyjścia na 0 zł w 2/2 to **14,29%**."
    )

    bench_keys = [
        ("v22_orig", "🧠 V22 Super-Selektor (Oryginalny)"),
        ("v22_22", "🎯 V22 Super-Selektor (Tryb 2/2)"),
        ("random", "🎲 Kontrola Losowa (Random)"),
    ] + [(f"W{w}", f"📌 Stałe V22 Okno {w} (#1+#2)") for w in V22_WINDOWS]

    bench_rows = []
    best_fixed_key = None
    best_fixed_pct = -1.0

    for k_id, label_m in bench_keys:
        sm = summarize_oos_log(suite["oos_logs"][k_id], stake_pln)
        g2 = sm["gap_22"]
        if k_id.startswith("W") and sm["pct_22"] > best_fixed_pct:
            best_fixed_pct = sm["pct_22"]
            best_fixed_key = k_id
        bench_rows.append({
            "Model": label_m,
            "Próby": sm["trials"],
            "Traf. 2/2": sm["hits_22"],
            "% 2/2": round(sm["pct_22"], 2),
            "z-score": round(sm["z_22"], 2),
            "% min.1/2": round(sm["pct_min1"], 1),
            "% 3/3": round(sm["pct_33"], 2),
            "≤10 los.": round(g2["pct_within_10"], 1),
            "Akt. odst.": g2["current_gap"],
            "Śr. odst.": round(g2["avg_gap"], 1) if g2["avg_gap"] is not None else np.nan,
            "Max odst.": g2["max_gap"],
            "Bilans 2L": round(sm["net2"], 0),
            "ROI 2L": round(sm["roi2"], 1),
        })

    df_bench = pd.DataFrame(bench_rows)

    def hl_bench(row):
        m = row["Model"]
        if m.startswith("🧠"):
            return ["background-color: rgba(255, 209, 102, 0.16);"] * len(row)
        if m.startswith("🎯"):
            return ["background-color: rgba(14, 165, 233, 0.16);"] * len(row)
        if m.startswith("🎲"):
            return ["background-color: rgba(168, 85, 247, 0.18);"] * len(row)
        return [""] * len(row)

    st.dataframe(
        df_bench.style.apply(hl_bench, axis=1),
        hide_index=True,
        use_container_width=True,
        height=440,
        column_config={
            "% 2/2": st.column_config.NumberColumn("% 2/2", format="%.2f%%"),
            "z-score": st.column_config.NumberColumn("z", format="%+.2f"),
            "% min.1/2": st.column_config.NumberColumn("min.1/2", format="%.1f%%"),
            "% 3/3": st.column_config.NumberColumn("3/3", format="%.2f%%"),
            "≤10 los.": st.column_config.NumberColumn("≤10 los.", format="%.1f%%"),
            "Śr. odst.": st.column_config.NumberColumn("Śr.", format="%.1f"),
            "Bilans 2L": st.column_config.NumberColumn("Bilans 2L", format="%+.0f zł"),
            "ROI 2L": st.column_config.NumberColumn("ROI", format="%+.1f%%"),
        },
    )

    # Krzywa kapitału OOS: V22 Oryginalny vs V22 Pod 2/2 vs Najlepsze Stałe Okno vs Random
    eq_series_map = {
        "V22 Oryginalny (OOS)": suite["oos_logs"]["v22_orig"],
        "V22 Pod 2/2 (OOS)": suite["oos_logs"]["v22_22"],
        f"Najlepsze stałe V22 (Okno {best_fixed_key[1:]})": suite["oos_logs"][best_fixed_key],
        "🎲 Kontrola Losowa (Random)": suite["oos_logs"]["random"],
    }
    n_eq = len(suite["oos_logs"]["v22_orig"])
    if n_eq >= 2:
        eq_records = []
        cums = {name: 0.0 for name in eq_series_map}
        for i in range(n_eq):
            row_e = {"Gra": i + 1}
            for name, lg in eq_series_map.items():
                cums[name] += payout_for_hits(lg[i]["c2"], KENO_PAYOUT_MULT_2, stake_pln) - stake_pln
                row_e[name] = cums[name]
            eq_records.append(row_e)

        df_eq = pd.DataFrame(eq_records).melt(id_vars=["Gra"], var_name="Model", value_name="Bilans (zł)")
        st.markdown(f"**Krzywa kapitału netto 2/2 (OOS, stawka {stake_pln:.0f} zł) — V22 vs Kontrola Losowa**")
        eq_chart = (
            alt.Chart(df_eq)
            .mark_line(strokeWidth=2)
            .encode(
                x=alt.X("Gra:Q", title="Kolejna sprawdzona gra (out-of-sample)"),
                y=alt.Y("Bilans (zł):Q", title="Skumulowany bilans 2/2 (zł)"),
                color=alt.Color(
                    "Model:N",
                    scale=alt.Scale(
                        domain=list(eq_series_map.keys()),
                        range=["#ffd166", "#38bdf8", "#4ade80", "#c084fc"],
                    ),
                    legend=alt.Legend(orient="top", title=None),
                ),
                tooltip=["Gra:Q", "Model:N", alt.Tooltip("Bilans (zł):Q", format="+.0f")],
            )
        )
        z_line = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(strokeDash=[4, 4], color="#94a3b8").encode(y="y:Q")
        st.altair_chart((eq_chart + z_line).properties(height=280), use_container_width=True)

    # Wykres ostatnich 50 odstępów 2/2 aktywnego Super-Selektora OOS
    hits_oos = [r for r in suite["oos_logs"][active_log_key] if r["hit_22"]]
    if len(hits_oos) >= 2:
        df_g = pd.DataFrame([{"target_id": str(r["target_id"]), "trial_idx": r["trial_idx"]} for r in hits_oos])
        df_g["Odstęp"] = df_g["trial_idx"].diff() - 1
        df_g = df_g.dropna(subset=["Odstęp"]).tail(50).reset_index(drop=True)
        df_g["Odstęp"] = df_g["Odstęp"].astype(int)

        st.markdown("**Ostatnie 50 odstępów (pudeł) między trafieniami 2/2 — aktywny V22 OOS**")
        ids_ord = df_g["target_id"].tolist()
        ticks = ids_ord[:: max(1, len(ids_ord) // 10)]
        g_line = (
            alt.Chart(df_g)
            .mark_line(point=True, color="#38bdf8", strokeWidth=2)
            .encode(
                x=alt.X("target_id:N", sort=ids_ord, title="Losowanie trafienia 2/2", axis=alt.Axis(values=ticks, labelAngle=-35)),
                y=alt.Y("Odstęp:Q", title="Pudła przed trafieniem"),
                tooltip=["target_id:N", "Odstęp:Q"],
            )
        )
        r_12 = alt.Chart(pd.DataFrame({"y": [12]})).mark_rule(strokeDash=[6, 4], color="#facc15", strokeWidth=1.6).encode(y="y:Q")
        st.altair_chart((g_line + r_12).properties(height=250), use_container_width=True)

# ---------------------------------------------------------------------
# ZAKŁADKA 4: PEŁNY RANKING 20 LICZB V22 + TABELA 1500 ⬜🔴 + 🟦 NIEBIESKA
# ---------------------------------------------------------------------
with tab_classic:
    st.subheader(f"📊 1. Pełny Ranking 20 liczb V22 (z #{last_draw_id} ➔ na #{target_draw_id})")
    r20_win = st.radio(
        "Okno dla Rankingu 20 liczb:",
        options=V22_WINDOWS,
        index=V22_WINDOWS.index(first_win),
        horizontal=True,
        key="tab4_r20_win",
    )
    st.dataframe(
        suite["live_ranking20_by_win"][r20_win],
        hide_index=True,
        use_container_width=True,
        height=440,
        column_config={
            "Score": st.column_config.ProgressColumn("Siła (Score)", format="%.1f pkt", min_value=0, max_value=100),
        },
    )

    st.divider()

    # --- TABELA NIEBIESKA 🟦 (STOS LIDERÓW / STAŁE KOLUMNY) Z PLIKU POCZĄTKOWEGO ---
    st.subheader("🟦 2. Tabela Niebieska: Śledzenie Pozycji (z obsługą przerwy nocnej)")
    b_c1, b_c2, b_c3 = st.columns([1.2, 0.9, 0.9])
    with b_c1:
        blue_win = st.radio("Okno rankingu pozycji:", options=[8, 10, 15, 20, 25], index=2, horizontal=True, key="tab4_blue_win")
    with b_c2:
        blue_steps = st.radio("Liczba wierszy 🟦:", options=[15, 20, 25, 30], index=0, horizontal=True, key="tab4_blue_steps")
    with b_c3:
        blue_mode = st.radio("Tryb 🟦:", options=["Stos liderów (B)", "Stałe kolumny (A)"], index=0, horizontal=True, key="tab4_blue_mode")

    n_all = len(df)
    all_sets_b = df["numbers_set"].tolist()
    all_lists_b = df["numbers_list"].tolist()
    all_ids_b = df["draw_id"].tolist()
    all_times_b = df["draw_time"].tolist()
    all_sess_b = df["session_id"].tolist()
    start_b_idx = max(blue_win - 1, n_all - 1 - blue_steps)

    def get_blue_ranking_step(t_idx):
        ws = max(0, t_idx - blue_win + 1)
        nums_t = all_lists_b[t_idx]
        tmp = []
        for p_i in range(20):
            hits = sum(
                1 for k in range(ws, t_idx)
                if all_sess_b[k] == all_sess_b[k + 1] and all_lists_b[k][p_i] in all_sets_b[k + 1]
            )
            tmp.append((hits, p_i + 1, nums_t[p_i]))
        tmp.sort(key=lambda x: (-x[0], x[1]))
        return tmp

    anchored_ord = [x[1] for x in get_blue_ranking_step(start_b_idx)]
    is_mb = blue_mode.startswith("Stos")

    hdr_b = "".join(
        f"<th class='c-pos'>M.{c}</th>" if is_mb else f"<th class='c-pos'>{c}<br><span style='font-size:8px;color:#8a94a6;'>P{anchored_ord[c-1]:02d}</span></th>"
        for c in range(1, 21)
    )
    b_rows_html = []
    for t in range(n_all - 1, start_b_idx - 1, -1):
        is_last_u = (t == n_all - 1)
        same_nxt = (not is_last_u) and (all_sess_b[t] == all_sess_b[t + 1])
        nxt_set = all_sets_b[t + 1] if same_nxt else set()
        step_r = get_blue_ranking_step(t) if is_mb else [(0, op, all_lists_b[t][op - 1]) for op in anchored_ord]

        cells_b = []
        r_sum = 0
        for _, op, bv in step_r:
            ptag = f"<span class='ptag'>P{op:02d}</span>" if is_mb else ""
            if is_last_u:
                cells_b.append(f"<td><div class='b-pend'>{bv:02d}{ptag}</div></td>")
            elif bv in nxt_set:
                r_sum += 1
                cells_b.append(f"<td><div class='b-hit'><span>{bv:02d}</span>{ptag}</div></td>")
            else:
                cells_b.append(f"<td><div class='b-miss'>{bv:02d}{ptag}</div></td>")

        sum_td = "<td class='b-sum-p'>⏳</td>" if is_last_u else (
            "<td class='b-sum-n'>🌙</td>" if not same_nxt else f"<td class='b-sum'>{r_sum}</td>"
        )
        b_rows_html.append(
            f"<tr><td class='sticky-col'><div class='st-tm'>{all_times_b[t]}</div><div class='st-id'>#{str(all_ids_b[t])[-4:]}</div></td>"
            f"{''.join(cells_b)}{sum_td}</tr>"
        )

    b_html = f"""
    <!DOCTYPE html><html><head><meta charset="utf-8"><style>
        body {{ margin:0;padding:0;background:#0e1117;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }}
        .wrap {{ max-height:520px;overflow:auto;border:1px solid #333945;border-radius:8px; }}
        table {{ width:100%;border-collapse:separate;border-spacing:0; }}
        thead th {{ position:sticky;top:0;background:#161922;z-index:10;border-bottom:2px solid #333945;padding:5px 2px;font-size:10.5px;color:#4da6ff;text-align:center; }}
        thead th.sticky-col {{ left:0;z-index:25;border-right:2px solid #333945;color:#e6e6e6; }}
        tbody td.sticky-col {{ position:sticky;left:0;z-index:5;background:#121620;border-right:2px solid #2e3545;padding:3px 5px;text-align:center; }}
        .st-tm {{ color:#f1f5f9;font-weight:700;font-size:11px; }} .st-id {{ color:#7c8698;font-size:9px; }}
        td {{ padding:3px 1px;text-align:center;border-right:1px solid #20242e;border-bottom:1px solid #232731; }}
        .ptag {{ font-size:8px;color:#7c8698;display:block;line-height:9px; }}
        .b-pend {{ color:#ffd166;font-weight:bold;font-size:11px; }}
        .b-miss {{ color:#a8b0c0;font-size:11px; }}
        .b-hit {{ display:inline-flex;flex-direction:column;align-items:center;justify-content:center;width:32px;height:27px;border:2px solid #00aaff;border-radius:4px;background:rgba(0,170,255,0.34);color:#fff;font-weight:bold;font-size:11px; }}
        .b-sum {{ color:#00aaff;font-weight:800;font-size:12px;border-left:2px solid #333945; }}
        .b-sum-p {{ color:#ffd166;font-size:11px;border-left:2px solid #333945; }}
        .b-sum-n {{ color:#c4b5fd;font-size:11px;border-left:2px solid #333945; }}
    </style></head><body><div class="wrap"><table>
        <thead><tr><th class="sticky-col" style="min-width:50px;">Czas</th>{hdr_b}<th style="border-left:2px solid #333945;">🟦</th></tr></thead>
        <tbody>{''.join(b_rows_html)}</tbody>
    </table></div></body></html>
    """
    components.html(b_html, height=540, scrolling=False)

    st.divider()

    # --- TABELA 1500 LOSOWAŃ (⬜ / 🔴) Z PRZYPIĘTYM CZASEM I CSV ---
    t4_1, t4_2 = st.columns([0.75, 0.25], vertical_alignment="center")
    with t4_1:
        st.subheader(f"📋 3. Archiwum 1500 Losowań Keno (⬜ / 🔴)")
    with t4_2:
        if st.button("🔄 Odśwież", use_container_width=True, key="btn_ref_tab4"):
            st.cache_data.clear()
            st.rerun()

    tc1, tc2, tc3 = st.columns([1.2, 0.8, 0.7], vertical_alignment="center")
    with tc1:
        v_opts = sorted(list(set([v for v in [100, 300, 500, 1000, len(df)] if v <= len(df)])))
        rows_show = st.radio(
            "Wiersze:", options=v_opts, index=v_opts.index(300) if 300 in v_opts else 0,
            horizontal=True, format_func=lambda x: f"Wszystkie ({x})" if x == len(df) else f"Ost. {x}",
        )
    with tc2:
        compact_t1500 = st.toggle("📱 Przypięty Czas (bez Data)", value=True, key="v22_t1500_compact")
    with tc3:
        export_cols = ["draw_id", "draw_date", "draw_time", "session_id", "night_break_before"] + [f"pos_{i}" for i in range(1, 21)]
        csv_bytes = df[export_cols].iloc[::-1].to_csv(index=False).encode("utf-8-sig")
        st.download_button(f"⬇️ CSV ({len(df)})", data=csv_bytes, file_name=f"keno_{len(df)}_losowan.csv", mime="text/csv", use_container_width=True)

    df_v = df.tail(rows_show).reset_index(drop=True)
    tot_v = len(df_v)
    hdr_20 = "".join(f"<th class='c-pos'>{c}</th>" for c in range(1, 21))
    left_hdr = "<th class='sticky-col' style='min-width:52px;'>Czas<br><span style='font-size:9px;color:#7c8698;'>Nr</span></th>" if compact_t1500 else "<th class='sticky-col' style='min-width:50px;'>Czas</th><th style='min-width:68px;'>Nr</th><th style='min-width:68px;'>Data</th>"
    colsp = 21 if compact_t1500 else 23

    t1500_rows = []
    for idx in range(tot_v - 1, -1, -1):
        row = df_v.iloc[idx]
        d_id, d_date, d_time, sid = str(row["draw_id"]), row["draw_date"], row["draw_time"], row["session_id"]
        nums = row["numbers_list"]
        nxt_s = df_v.iloc[idx + 1]["numbers_set"] if (idx + 1 < tot_v and df_v.iloc[idx + 1]["session_id"] == sid) else set()
        prv_s = df_v.iloc[idx - 1]["numbers_set"] if (idx - 1 >= 0 and df_v.iloc[idx - 1]["session_id"] == sid) else set()

        c_html = []
        for n in nums:
            src, hit = (n in nxt_s), (n in prv_s)
            if src and hit:
                c_html.append(f"<td><span class='sq'><span class='ci-in'>{n:02d}</span></span></td>")
            elif src:
                c_html.append(f"<td><span class='sq-only'>{n:02d}</span></td>")
            elif hit:
                c_html.append(f"<td><span class='ci-only'>{n:02d}</span></td>")
            else:
                c_html.append(f"<td><span class='dim'>{n:02d}</span></td>")

        l_td = (
            f"<td class='sticky-col' title='#{d_id} ({d_date})'><div class='st-tm'>{d_time}</div><div class='st-id'>#{d_id[-4:]}</div></td>"
            if compact_t1500
            else f"<td class='sticky-col'><span class='st-tm'>{d_time}</span></td><td class='c-id'>{d_id}</td><td class='c-dt'>{d_date}</td>"
        )
        t1500_rows.append(f"<tr>{l_td}{''.join(c_html)}</tr>")
        if row["night_break_before"] and idx > 0:
            ptm = df_v.iloc[idx - 1]["draw_time"]
            t1500_rows.append(f"<tr class='night-row'><td colspan='{colsp}'>&#127769; PRZERWA NOCNA ({ptm} &#10140; {d_time}) — {d_date}</td></tr>")

    t1500_rows.append(f"<tr class='spacer-row'><td colspan='{colsp}'></td></tr>")
    html_1500 = f"""
    <!DOCTYPE html><html><head><meta charset="utf-8"><style>
        body {{ margin:0;padding:0;background:#0e1117;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif; }}
        .wrap {{ max-height:620px;overflow:auto;border:1px solid #333945;border-radius:8px; }}
        table {{ width:100%;border-collapse:separate;border-spacing:0; }}
        thead th {{ position:sticky;top:0;background:#161922;z-index:10;border-bottom:2px solid #333945;padding:6px 4px;text-align:left;color:#e6e6e6;font-size:11px; }}
        thead th.sticky-col {{ left:0;z-index:25;background:#161922;border-right:2px solid #333945;text-align:center; }}
        tbody td.sticky-col {{ position:sticky;left:0;z-index:5;background:#121620;border-right:2px solid #2e3545;padding:3px 5px;text-align:center;white-space:nowrap; }}
        .st-tm {{ color:#f1f5f9;font-weight:700;font-size:11px; }} .st-id {{ color:#7c8698;font-size:9px; }}
        th.c-pos {{ text-align:center;color:#4da6ff;min-width:30px;border-right:1px solid #2a2e39; }}
        td {{ padding:3px 2px;text-align:center;border-right:1px solid #20242e;border-bottom:1px solid #232731; }}
        td.c-id {{ padding:5px 6px;text-align:left;font-weight:bold;color:#fff;font-size:11px;white-space:nowrap; }}
        td.c-dt {{ padding:5px 4px;text-align:left;color:#7c8698;font-size:10px;white-space:nowrap; }}
        .dim {{ color:#a8b0c0;font-size:11px; }}
        .sq {{ display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;border:2px solid #fff;border-radius:4px;box-sizing:border-box; }}
        .ci-in {{ display:inline-flex;align-items:center;justify-content:center;width:20px;height:20px;border:2px solid #ff3333;border-radius:50%;background:rgba(255,51,51,0.3);color:#ff5555;font-weight:bold;font-size:11px;box-sizing:border-box; }}
        .sq-only {{ display:inline-flex;align-items:center;justify-content:center;width:26px;height:26px;border:2px solid #fff;border-radius:4px;background:rgba(255,255,255,0.08);color:#fff;font-weight:bold;font-size:11px;box-sizing:border-box; }}
        .ci-only {{ display:inline-flex;align-items:center;justify-content:center;width:24px;height:24px;border:2px solid #ff3333;border-radius:50%;background:rgba(255,51,51,0.25);color:#ff5555;font-weight:bold;font-size:11px;box-sizing:border-box; }}
        tr.night-row td {{ background:#211938;color:#c7a6ff;font-weight:600;font-size:11px;padding:6px 10px;text-align:left;border-top:1px solid #593ea8;border-bottom:1px solid #593ea8; }}
        tr.spacer-row td {{ height:74px;border:none;background:transparent; }}
    </style></head><body><div class="wrap"><table>
        <thead><tr>{left_hdr}{hdr_20}</tr></thead>
        <tbody>{''.join(t1500_rows)}</tbody>
    </table></div></body></html>
    """
    components.html(html_1500, height=640, scrolling=False)

st.markdown("<div style='height: 84px;'></div>", unsafe_allow_html=True)
