import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import altair as alt
import requests
from bs4 import BeautifulSoup
import re
import datetime

try:
    from zoneinfo import ZoneInfo
    WARSAW_TZ = ZoneInfo("Europe/Warsaw")
except Exception:
    WARSAW_TZ = datetime.timezone(datetime.timedelta(hours=1))

st.set_page_config(
    page_title="Keno 1500 — Stała Taktyka (Szybka Decyzja)",
    layout="wide",
)

# =====================================================================
# STAŁE, PRAWDOPODOBIEŃSTWA I KONFIGURACJA STAŁEGO SILNIKA KONSENSUSOWEGO
# =====================================================================
CONSENSUS_WINDOWS = (5, 6, 7, 8, 9)
LAB_WINDOWS = [3, 4, 5, 6, 7, 8, 9, 10, 12, 15, 20, 25]

# Stałe wagi zablokowanego modelu (nie zmieniają się po odświeżeniu)
W_POS_T1 = 0.45
W_FREQ = 0.35
W_STREAK = 0.20
W_COOC_PAIR = 0.60

# Standardowe mnożniki wygranych Keno PL (względem stawki bazowej 2 zł)
KENO_PAYOUT_MULT_2 = {2: 7.0}                           # 2/2 -> 14 zł przy 2 zł
KENO_PAYOUT_MULT_3 = {2: 2.0, 3: 9.0}                   # 2/3 -> 4 zł, 3/3 -> 18 zł
KENO_PAYOUT_MULT_4 = {2: 1.0, 3: 2.0, 4: 30.0}          # 2/4 -> 2 zł, 3/4 -> 4 zł, 4/4 -> 60 zł

# Dokładne prawdopodobieństwa losowe Keno (20 z 70)
PROB_2_2_T1 = (20 / 70) * (19 / 69) * 100.0                                  # 7.87%
PROB_3_3_T1 = (20 / 70) * (19 / 69) * (18 / 68) * 100.0                      # 2.08%
PROB_2PLUS_T1 = (
    (3 * 20 * 19 * 50 + 20 * 19 * 18) / (70 * 69 * 68)
) * 100.0                                                                    # 19.44%
PROB_0_4_T1 = (50 * 49 * 48 * 47) / (70 * 69 * 68 * 67) * 100.0
PROB_1_4_T1 = (4 * 20 * 50 * 49 * 48) / (70 * 69 * 68 * 67) * 100.0
PROB_2PLUS4_T1 = 100.0 - PROB_0_4_T1 - PROB_1_4_T1                           # 32.13%

# Szansa na trafienie co najmniej raz w ciągu <=10 losowań (losowo)
PROB_2_2_IN_10 = (1.0 - (1.0 - PROB_2_2_T1 / 100.0) ** 10) * 100.0           # 55.94%
PROB_2PLUS4_IN_10 = (1.0 - (1.0 - PROB_2PLUS4_T1 / 100.0) ** 10) * 100.0     # 97.93%

# Średnia liczba pudeł między trafieniami (0 = trafienie po trafieniu)
EXP_MISS_2_2_T1 = (100.0 - PROB_2_2_T1) / PROB_2_2_T1                        # 11.7
EXP_MISS_3_3_T1 = (100.0 - PROB_3_3_T1) / PROB_3_3_T1                        # 47.0
EXP_MISS_2PLUS_T1 = (100.0 - PROB_2PLUS_T1) / PROB_2PLUS_T1                  # 4.1
EXP_MISS_2PLUS4_T1 = (100.0 - PROB_2PLUS4_T1) / PROB_2PLUS4_T1               # 2.1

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
    """
    Wyznacza dokładny obiekt datetime kolejnego losowania w strefie Europe/Warsaw
    z uwzględnieniem przerwy nocnej 23:54 -> 06:30.
    """
    now_pl = datetime.datetime.now(WARSAW_TZ)
    mins = parse_time_to_minutes(last_time_str)
    if mins is None:
        return None, "--:--", False

    # Ustalenie daty ostatniego losowania
    base_date = now_pl.date()
    if isinstance(last_date_str, str) and re.match(r"^\d{2}-\d{2}-\d{4}$", last_date_str.strip()):
        try:
            base_date = datetime.datetime.strptime(last_date_str.strip(), "%d-%m-%Y").date()
        except Exception:
            base_date = now_pl.date()
    else:
        # Gdy rekord pochodzi ze strony głównej bez daty i jest tuż po północy (np. 00:05 dla losowania 23:54)
        if now_pl.hour < 5 and mins >= 22 * 60:
            base_date = (now_pl - datetime.timedelta(days=1)).date()

    h, m = divmod(mins, 60)
    last_dt = datetime.datetime(base_date.year, base_date.month, base_date.day, h, m, tzinfo=WARSAW_TZ)

    if mins >= SESSION_END_MIN:
        next_day = base_date + datetime.timedelta(days=1)
        next_dt = datetime.datetime(next_day.year, next_day.month, next_day.day, 6, 30, tzinfo=WARSAW_TZ)
        return next_dt, "06:30 (jutro po przerwie 23:54➔06:30)", True
    if mins < SESSION_START_MIN:
        next_dt = datetime.datetime(base_date.year, base_date.month, base_date.day, 6, 30, tzinfo=WARSAW_TZ)
        return next_dt, "06:30 (start sesji)", False

    next_dt = last_dt + datetime.timedelta(minutes=4)
    if (next_dt.hour * 60 + next_dt.minute) > SESSION_END_MIN or next_dt.date() != base_date:
        next_day = base_date + datetime.timedelta(days=1)
        next_dt = datetime.datetime(next_day.year, next_day.month, next_day.day, 6, 30, tzinfo=WARSAW_TZ)
        return next_dt, "06:30 (jutro po przerwie 23:54➔06:30)", True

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


# =====================================================================
# POBIERANIE 1500 LOSOWAŃ KENO (STREFY CZASOWE PL + CACHE 30s)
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
            f"🟢 {len(df)} losowań ({n_sessions} sesji, przerwa 23:54➔06:30) • pobrano: {fetched_at}",
        )

    return pd.DataFrame(), "Nie udało się pobrać danych archiwalnych ze strony wynikikeno.pl."


# =====================================================================
# STAŁY SILNIK KONSENSUSOWY (100% DETERMINISTYCZNY PO DRAW_ID)
# =====================================================================
def precompute_matrices(df: pd.DataFrame):
    n = len(df)
    pos_matrix = np.zeros((n, 20), dtype=np.int16)
    num_present = np.zeros((n, 71), dtype=np.int16)
    pos_hit_next = np.zeros((n, 20), dtype=np.int16)
    streak_mat = np.zeros((n, 71), dtype=np.int16)

    sessions = df["session_id"].to_numpy()
    sets_list = df["numbers_set"].tolist()
    lists_list = df["numbers_list"].tolist()
    ids_int = df["nr_int"].to_numpy(dtype=np.int64)

    for i in range(n):
        nums = lists_list[i]
        pos_matrix[i, :] = nums
        num_present[i, nums] = 1

        if i > 0 and sessions[i] == sessions[i - 1]:
            for num in nums:
                streak_mat[i, num] = streak_mat[i - 1, num] + 1
        else:
            for num in nums:
                streak_mat[i, num] = 1

        if i + 1 < n and sessions[i] == sessions[i + 1]:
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
        "streak_mat": streak_mat,
        "prefix_num": prefix_num,
        "prefix_pos_hit": prefix_pos_hit,
        "sessions": sessions,
        "sets_list": sets_list,
        "ids": df["draw_id"].tolist(),
        "ids_int": ids_int,
        "dates": df["draw_date"].tolist(),
        "times": df["draw_time"].tolist(),
    }


def invariant_tie_jitter(ball_values: np.ndarray, draw_id_int: int) -> np.ndarray:
    """
    Deterministyczny tie-breaker zależny wyłącznie od numeru losowania (draw_id),
    a NIE od indeksu w tabeli — dzięki temu historia nigdy nie przesuwa się po odświeżeniu.
    """
    b_u = ball_values.astype(np.uint64)
    d_u = np.uint64(int(draw_id_int))
    h = (b_u * np.uint64(2654435761) ^ (d_u * np.uint64(2246822519))) & np.uint64(0xFFFFFFFF)
    h = ((h >> np.uint64(16)) ^ h) * np.uint64(0x45D9F3B) & np.uint64(0xFFFFFFFF)
    return (h.astype(np.float64) / 4294967296.0) * 1e-5


def predict_locked_model_at_step(t: int, windows_tuple: tuple, data: dict):
    """
    Jednolity, zablokowany model wielosygnałowy (Pozycje T+1 + Częstotliwość + Ciąg + Co-occurrence)
    uśredniony po przekazanym koszyku okien (domyślnie Z5–Z9).
    Zwraca: (top5, details_dict)
    """
    balls_t = data["pos_matrix"][t]
    draw_id_int = int(data["ids_int"][t])

    # Ustalenie dostępnych okien mieszczących się w bieżącej sesji dziennej
    sess_t = data["sessions"][t]
    sess_start = t
    while sess_start > 0 and data["sessions"][sess_start - 1] == sess_t:
        sess_start -= 1
    avail_in_session = t - sess_start + 1

    active_windows = [w for w in windows_tuple if w <= avail_in_session]
    is_warmup = False
    if not active_windows:
        # Pierwsze poranne losowania (06:30–06:46): używamy wszystkich dostępnych losowań z dzisiejszej sesji
        active_windows = [max(1, avail_in_session)]
        is_warmup = True

    pos_acc = np.zeros(20, dtype=np.float64)
    freq_acc = np.zeros(20, dtype=np.float64)

    for w in active_windows:
        start = t - w + 1
        if w > 1:
            pos_hits = (data["prefix_pos_hit"][t] - data["prefix_pos_hit"][start]).astype(np.float64)
            pos_acc += pos_hits / float(w - 1)
        freq_w = (data["prefix_num"][t + 1, balls_t] - data["prefix_num"][start, balls_t]).astype(np.float64)
        freq_acc += freq_w / float(w)

    n_w = float(len(active_windows))
    pos_avg = pos_acc / n_w
    freq_avg = freq_acc / n_w

    streak_raw = data["streak_mat"][t, balls_t].astype(np.float64)
    streak_norm = np.minimum(np.maximum(streak_raw - 1.0, 0.0), 3.0) / 3.0

    # Współwystępowanie par w największym aktywnym oknie z koszyka (standardowo Z9)
    w_cooc = max(active_windows)
    X = data["num_present"][t - w_cooc + 1 : t + 1][:, balls_t].astype(np.float64)
    cooc_mat = (X.T @ X) / float(w_cooc)

    # Znormalizowana siła pojedynczej liczby (0..1)
    s_ball = W_POS_T1 * pos_avg + W_FREQ * freq_avg + W_STREAK * streak_norm
    jit = invariant_tie_jitter(balls_t, draw_id_int)

    # Wybór głównej dwójki (#1, #2) maksymalizującej siłę indywidualną + synergię współwystępowania
    pair_score = (
        s_ball[:, None]
        + s_ball[None, :]
        + W_COOC_PAIR * cooc_mat
        + (jit[:, None] + jit[None, :])
    )
    pair_score[np.tril_indices(20)] = -1e9
    flat_best = int(np.argmax(pair_score))
    i_b, j_b = divmod(flat_best, 20)

    if (s_ball[j_b] + jit[j_b]) > (s_ball[i_b] + jit[i_b]):
        i_b, j_b = j_b, i_b

    # Dobór #3, #4, #5: najwyższa siła + synergia z główną parą (#1, #2)
    rest_score = s_ball + 0.35 * (cooc_mat[:, i_b] + cooc_mat[:, j_b]) + jit
    rest_score[i_b] = -1e9
    rest_score[j_b] = -1e9
    rest_order = np.argsort(-rest_score, kind="mergesort")[:3]

    chosen_idx = [i_b, j_b, int(rest_order[0]), int(rest_order[1]), int(rest_order[2])]
    top5 = [int(balls_t[p]) for p in chosen_idx]

    info = {
        "active_windows": active_windows,
        "is_warmup": is_warmup,
        "avail_in_session": avail_in_session,
        "cooc_hits": int(round(cooc_mat[i_b, j_b] * w_cooc)),
        "w_cooc": w_cooc,
        "pair_strength": float(s_ball[i_b] + s_ball[j_b]),
    }
    return top5, info


def compute_gap_and_within10_stats(hit_trial_indices: list, total_trials: int) -> dict:
    """
    Oblicza odstępy (liczba pudeł, 0 = trafienie po trafieniu) oraz udział serii
    zakończonych w <=10 losowaniach (czyli max 9 pudeł przed trafieniem).
    """
    if total_trials <= 0:
        return {
            "hits": 0,
            "current_gap": 0,
            "avg_gap": None,
            "median_gap": None,
            "min_gap": None,
            "max_gap": 0,
            "pct_within_10": 0.0,
            "cnt_within_10": 0,
            "total_closed_series": 0,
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
            "pct_within_10": 0.0,
            "cnt_within_10": 0,
            "total_closed_series": 0,
            "last_gaps": [],
        }

    gaps_between = [
        hit_trial_indices[i] - hit_trial_indices[i - 1] - 1
        for i in range(1, len(hit_trial_indices))
    ]
    leading_gap = int(hit_trial_indices[0])
    current_gap = int((total_trials - 1) - hit_trial_indices[-1])

    # Trafienie "do 10. losowania" = maksymalnie 9 pudeł (odstęp <= 9)
    closed_total = len(gaps_between)
    cnt_le_10 = sum(1 for g in gaps_between if g <= 9)
    pct_le_10 = (cnt_le_10 / closed_total * 100.0) if closed_total > 0 else 0.0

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
        "pct_within_10": pct_le_10,
        "cnt_within_10": cnt_le_10,
        "total_closed_series": closed_total,
        "last_gaps": gaps_between[-10:],
    }


def evaluate_model_history(data: dict, windows_tuple: tuple, stake: float = 2.0):
    """
    Uczciwy backtest walk-forward na wszystkich 1500 losowaniach z poszanowaniem
    przerwy nocnej 23:54 -> 06:30.
    """
    n = data["n"]
    sessions = data["sessions"]
    sets_list = data["sets_list"]
    req_w = max(windows_tuple)

    all_log = []
    idx_p12 = []
    idx_p13 = []
    idx_p23 = []
    idx_33 = []
    idx_2p3 = []
    idx_2p4 = []

    win2 = win3 = win4 = 0.0

    for t in range(req_w - 1, n - 1):
        # Pełne okno w ramach jednej sesji + T+1 w tej samej sesji (bez przejścia przez noc)
        if sessions[t - req_w + 1] != sessions[t]:
            continue
        if sessions[t] != sessions[t + 1]:
            continue

        top5, _ = predict_locked_model_at_step(t, windows_tuple, data)
        p1, p2, p3, p4, p5 = top5
        nxt = sets_list[t + 1]

        h1, h2, h3, h4, h5 = (p1 in nxt), (p2 in nxt), (p3 in nxt), (p4 in nxt), (p5 in nxt)
        c2 = int(h1) + int(h2)
        c3 = c2 + int(h3)
        c4 = c3 + int(h4)

        hit_p12 = h1 and h2
        hit_p13 = h1 and h3
        hit_p23 = h2 and h3
        hit_33 = (c3 == 3)
        hit_2p3 = (c3 >= 2)
        hit_2p4 = (c4 >= 2)

        t_idx = len(all_log)
        if hit_p12:
            idx_p12.append(t_idx)
        if hit_p13:
            idx_p13.append(t_idx)
        if hit_p23:
            idx_p23.append(t_idx)
        if hit_33:
            idx_33.append(t_idx)
        if hit_2p3:
            idx_2p3.append(t_idx)
        if hit_2p4:
            idx_2p4.append(t_idx)

        win2 += payout_for_hits(c2, KENO_PAYOUT_MULT_2, stake)
        win3 += payout_for_hits(c3, KENO_PAYOUT_MULT_3, stake)
        win4 += payout_for_hits(c4, KENO_PAYOUT_MULT_4, stake)

        all_log.append({
            "trial_idx": t_idx,
            "session_id": int(sessions[t + 1]),
            "target_id": data["ids"][t + 1],
            "target_date": data["dates"][t + 1],
            "target_time": data["times"][t + 1],
            "top5": top5,
            "flags": (h1, h2, h3, h4, h5),
            "c2": c2,
            "c3": c3,
            "c4": c4,
            "hit_p12": hit_p12,
            "hit_p13": hit_p13,
            "hit_p23": hit_p23,
            "hit_33": hit_33,
            "hit_2p3": hit_2p3,
            "hit_2p4": hit_2p4,
        })

    # Predykcja na żywo dla kolejnego losowania (t = n - 1)
    next_top5, next_meta = predict_locked_model_at_step(n - 1, windows_tuple, data)

    trials = len(all_log)
    cost = trials * stake

    def fin(w_val):
        net = w_val - cost
        roi = (net / cost * 100.0) if cost > 0 else 0.0
        return {"win": w_val, "cost": cost, "net": net, "roi": roi}

    return {
        "windows": windows_tuple,
        "trials": trials,
        "pct_p12": (len(idx_p12) / trials * 100.0) if trials else 0.0,
        "pct_p13": (len(idx_p13) / trials * 100.0) if trials else 0.0,
        "pct_p23": (len(idx_p23) / trials * 100.0) if trials else 0.0,
        "pct_33": (len(idx_33) / trials * 100.0) if trials else 0.0,
        "pct_2p3": (len(idx_2p3) / trials * 100.0) if trials else 0.0,
        "pct_2p4": (len(idx_2p4) / trials * 100.0) if trials else 0.0,
        "z_p12": z_score_prop(len(idx_p12), trials, PROB_2_2_T1),
        "gap_p12": compute_gap_and_within10_stats(idx_p12, trials),
        "gap_p13": compute_gap_and_within10_stats(idx_p13, trials),
        "gap_p23": compute_gap_and_within10_stats(idx_p23, trials),
        "gap_33": compute_gap_and_within10_stats(idx_33, trials),
        "gap_2p3": compute_gap_and_within10_stats(idx_2p3, trials),
        "gap_2p4": compute_gap_and_within10_stats(idx_2p4, trials),
        "fin_2": fin(win2),
        "fin_3": fin(win3),
        "fin_4": fin(win4),
        "next_top5": next_top5,
        "next_meta": next_meta,
        "log": all_log,
    }


def compute_window_agreement(data: dict, target_pair_nums: tuple, active_windows: list):
    """Sprawdza, ile pojedynczych okien z koszyka Z5–Z9 umieszcza wybrane 2 liczby w swoim Top 3."""
    n = data["n"]
    agree_both_top3 = 0
    agree_any_top2 = 0
    per_win_summary = []
    a, b = target_pair_nums

    for w in active_windows:
        t5, _ = predict_locked_model_at_step(n - 1, (w,), data)
        top3_set = set(t5[:3])
        if a in top3_set and b in top3_set:
            agree_both_top3 += 1
        if a in t5[:2] or b in t5[:2]:
            agree_any_top2 += 1
        per_win_summary.append(f"Z{w}: {t5[0]:02d},{t5[1]:02d} ({t5[2]:02d})")

    return agree_both_top3, agree_any_top2, len(active_windows), per_win_summary


# =====================================================================
# KOMPONENT 1: KARTA SZYBKIEJ DECYZJI + ŻYWY ZEGAR ODLICZAJĄCY
# =====================================================================
def render_decision_hero(
    res: dict,
    next_draw_id: int,
    next_dt,
    next_time_label: str,
    is_night_pause: bool,
    agree_cnt: int,
    agree_total: int,
    alert_thresh_2: int,
    stake: float,
):
    top5 = res["next_top5"]
    g2 = res["gap_p12"]
    g4 = res["gap_2p4"]
    meta = res["next_meta"]

    akt_2 = g2["current_gap"]
    is_yellow = akt_2 > alert_thresh_2
    target_ms = int(next_dt.timestamp() * 1000) if next_dt is not None else 0

    warmup_badge = (
        f"<span class='chip chip-warn'>&#9203; Rozgrzewka poranna ({meta['avail_in_session']}/9 los.)</span>"
        if meta["is_warmup"]
        else "<span class='chip chip-lock'>&#128274; STAŁA TAKTYKA Z5–Z9</span>"
    )
    alert_chip = (
        f"<span class='chip chip-alert'>&#9888; SERIA BEZ 2/2: {akt_2} (&gt;{alert_thresh_2})</span>"
        if is_yellow
        else f"<span class='chip chip-ok'>Odstęp 2/2: {akt_2} / {alert_thresh_2}</span>"
    )

    html = f"""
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
            .hero {{
                max-width: 720px;
                margin: 0 auto;
                background: linear-gradient(160deg, #121c2e 0%, #0b111d 100%);
                border: 2px solid {'#facc15' if is_yellow else '#0ea5e9'};
                border-radius: 14px;
                padding: 14px 14px 12px 14px;
            }}
            .top-row {{
                display: flex;
                justify-content: space-between;
                align-items: center;
                flex-wrap: wrap;
                gap: 6px;
                margin-bottom: 10px;
            }}
            .draw-meta {{
                font-size: 13px;
                color: #cbd5e1;
            }}
            .draw-meta b {{ color: #ffffff; }}
            .timer-box {{
                background: #172033;
                border: 1px solid #334155;
                border-radius: 8px;
                padding: 4px 10px;
                font-size: 13px;
                font-weight: 800;
                color: #38bdf8;
                font-variant-numeric: tabular-nums;
            }}
            .timer-warn {{ color: #facc15; border-color: #ca8a04; }}
            .timer-urgent {{ color: #f87171; border-color: #dc2626; }}
            .chips-row {{
                display: flex;
                flex-wrap: wrap;
                gap: 6px;
                margin-bottom: 12px;
            }}
            .chip {{
                font-size: 11px;
                font-weight: 700;
                padding: 2px 8px;
                border-radius: 999px;
            }}
            .chip-lock {{ background: #172554; color: #93c5fd; border: 1px solid #1d4ed8; }}
            .chip-ok {{ background: #142922; color: #86efac; border: 1px solid #166534; }}
            .chip-alert {{ background: #facc15; color: #1c1503; }}
            .chip-warn {{ background: #422006; color: #fde047; border: 1px solid #a16207; }}
            .chip-agree {{ background: #1e1b4b; color: #c4b5fd; border: 1px solid #4c1d95; }}

            .balls-stage {{
                display: flex;
                align-items: center;
                justify-content: center;
                gap: 12px;
                padding: 6px 0 10px 0;
                flex-wrap: wrap;
            }}
            .main-pair {{
                display: inline-flex;
                gap: 12px;
                padding: 8px 14px;
                background: rgba(14, 165, 233, 0.12);
                border: 1.5px solid rgba(56, 189, 248, 0.55);
                border-radius: 14px;
            }}
            .ball-main {{
                width: 66px;
                height: 66px;
                border-radius: 50%;
                background: radial-gradient(circle at 30% 30%, #38bdf8, #0284c7);
                color: #06101c;
                font-size: 29px;
                font-weight: 900;
                display: flex;
                align-items: center;
                justify-content: center;
                box-shadow: 0 0 16px rgba(14, 165, 233, 0.65);
                font-variant-numeric: tabular-nums;
            }}
            .aux-group {{
                display: inline-flex;
                flex-direction: column;
                align-items: center;
                gap: 4px;
            }}
            .aux-lbl {{
                font-size: 10px;
                color: #94a3b8;
                text-transform: uppercase;
                letter-spacing: 0.4px;
            }}
            .aux-balls {{
                display: inline-flex;
                gap: 8px;
            }}
            .ball-aux {{
                width: 46px;
                height: 46px;
                border-radius: 50%;
                background: #172033;
                border: 2px dashed #4ade80;
                color: #86efac;
                font-size: 18px;
                font-weight: 800;
                display: flex;
                align-items: center;
                justify-content: center;
                font-variant-numeric: tabular-nums;
            }}
            .ball-5 {{
                border-color: #64748b;
                color: #94a3b8;
                width: 40px;
                height: 40px;
                font-size: 15px;
                align-self: center;
            }}

            .stats-grid {{
                display: grid;
                grid-template-columns: repeat(4, minmax(0, 1fr));
                gap: 6px;
                margin-top: 8px;
            }}
            @media (max-width: 520px) {{
                .stats-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
            }}
            .stat-box {{
                background: #0f1523;
                border: 1px solid #232d42;
                border-radius: 8px;
                padding: 7px 8px;
            }}
            .st-lbl {{ font-size: 10px; color: #94a3b8; margin-bottom: 2px; }}
            .st-val {{ font-size: 16px; font-weight: 800; color: #f8fafc; line-height: 1.15; }}
            .st-sub {{ font-size: 10px; color: #7c8798; margin-top: 2px; }}
            .c-green {{ color: #4ade80; }}
            .c-yellow {{ color: #facc15; }}
            .c-red {{ color: #f87171; }}
            .c-cyan {{ color: #38bdf8; }}
        </style>
    </head>
    <body>
        <div class="hero">
            <div class="top-row">
                <div class="draw-meta">
                    Typ na losowanie <b>#{next_draw_id}</b> ({next_time_label})
                </div>
                <div id="countdown" class="timer-box">&#9201; --:--</div>
            </div>

            <div class="chips-row">
                {warmup_badge}
                <span class="chip chip-agree">Zgodność Z5–Z9: {agree_cnt}/{agree_total}</span>
                {alert_chip}
            </div>

            <div class="balls-stage">
                <div class="main-pair" title="Główna dwójka 2/2">
                    <div class="ball-main">{top5[0]:02d}</div>
                    <div class="ball-main">{top5[1]:02d}</div>
                </div>
                <div class="aux-group">
                    <div class="aux-lbl">Do 4 liczb &nbsp;|&nbsp; #5</div>
                    <div class="aux-balls">
                        <div class="ball-aux" title="#3">{top5[2]:02d}</div>
                        <div class="ball-aux" title="#4">{top5[3]:02d}</div>
                        <div class="ball-aux ball-5" title="#5 rezerwa">{top5[4]:02d}</div>
                    </div>
                </div>
            </div>

            <div class="stats-grid">
                <div class="stat-box">
                    <div class="st-lbl">Trafialność 2/2 (1500)</div>
                    <div class="st-val {'c-green' if res['pct_p12'] >= PROB_2_2_T1 else ''}">{res['pct_p12']:.2f}%</div>
                    <div class="st-sub">{g2['hits']}x • losowo {PROB_2_2_T1:.2f}%</div>
                </div>
                <div class="stat-box">
                    <div class="st-lbl">Serie w &le;10 losowań</div>
                    <div class="st-val {'c-green' if g2['pct_within_10'] >= PROB_2_2_IN_10 else ''}">{g2['pct_within_10']:.1f}%</div>
                    <div class="st-sub">{g2['cnt_within_10']}/{g2['total_closed_series']} • losowo {PROB_2_2_IN_10:.1f}%</div>
                </div>
                <div class="stat-box">
                    <div class="st-lbl">Odstęp 2/2 (pudła)</div>
                    <div class="st-val {'c-yellow' if is_yellow else 'c-cyan'}">akt. {akt_2}</div>
                    <div class="st-sub">śr. {fmt_opt(g2['avg_gap'])} • max {g2['max_gap']}</div>
                </div>
                <div class="stat-box">
                    <div class="st-lbl">Wariant 4L (2+/4)</div>
                    <div class="st-val c-green">{res['pct_2p4']:.1f}%</div>
                    <div class="st-sub">akt. {g4['current_gap']} • max {g4['max_gap']}</div>
                </div>
            </div>
        </div>

        <script>
            const targetMs = {target_ms};
            const isNight = {'true' if is_night_pause else 'false'};
            const el = document.getElementById("countdown");

            function tick() {{
                if (!targetMs) {{
                    el.textContent = "⏳ Brak czasu";
                    return;
                }}
                const diff = targetMs - Date.now();
                el.className = "timer-box";

                if (diff > 0) {{
                    const totSec = Math.floor(diff / 1000);
                    const h = Math.floor(totSec / 3600);
                    const m = Math.floor((totSec % 3600) / 60);
                    const s = totSec % 60;
                    const mm = String(m).padStart(2, "0");
                    const ss = String(s).padStart(2, "0");
                    if (isNight || h > 0) {{
                        el.textContent = "🌙 " + h + "h " + mm + "m do 06:30";
                    }} else {{
                        el.textContent = "⏱️ " + mm + ":" + ss;
                        if (totSec <= 25) el.classList.add("timer-urgent");
                        else if (totSec <= 60) el.classList.add("timer-warn");
                    }}
                }} else if (diff > -180000) {{
                    el.textContent = "🔄 Wynik gotowy — Odśwież";
                    el.classList.add("timer-warn");
                }} else {{
                    el.textContent = "🔄 Kliknij Odśwież";
                    el.classList.add("timer-urgent");
                }}
            }}
            tick();
            setInterval(tick, 1000);
        </script>
    </body>
    </html>
    """
    components.html(html, height=288, scrolling=False)


# =====================================================================
# KOMPONENT 2: MAPA KAFELKÓW + MOBILNA TABELA STAŁEJ TAKTYKI
# =====================================================================
def render_heatmap_and_table(
    res: dict,
    view_mode: str,
    alert_2: int,
    alert_4: int,
    n_games: int,
    next_draw_id: int,
    next_time_short: str,
    stake: float,
):
    raw_log = res["log"]
    if not raw_log:
        st.info("Za mało losowań w historii do wyświetlenia mapy.")
        return

    is_quad = (view_mode == "quad")
    thresh = alert_4 if is_quad else alert_2

    # Pełny przebieg chronologiczny od początku 1500 losowań -> ciągły, prawdziwy odstęp
    gap2 = gap4 = 0
    enriched = []
    for r in raw_log:
        gap2 = 0 if r["hit_p12"] else (gap2 + 1)
        gap4 = 0 if r["hit_2p4"] else (gap4 + 1)
        active_hit = r["hit_2p4"] if is_quad else r["hit_p12"]
        active_gap = gap4 if is_quad else gap2
        is_warn = (not active_hit) and (active_gap > thresh)

        win_step = (
            payout_for_hits(r["c4"], KENO_PAYOUT_MULT_4, stake)
            if is_quad
            else payout_for_hits(r["c2"], KENO_PAYOUT_MULT_2, stake)
        )
        enriched.append({
            **r,
            "active_hit": active_hit,
            "active_gap": active_gap,
            "is_warn": is_warn,
            "net_step": win_step - stake,
        })

    slice_rows = enriched[-n_games:] if len(enriched) > n_games else enriched
    total_n = len(slice_rows)
    cnt_hit = sum(1 for r in slice_rows if r["active_hit"])
    cnt_33 = sum(1 for r in slice_rows if r["hit_33"])
    cnt_2p3 = sum(1 for r in slice_rows if r["hit_2p3"])
    cnt_44 = sum(1 for r in slice_rows if r["c4"] == 4)
    cnt_34 = sum(1 for r in slice_rows if r["c4"] == 3)
    cnt_24 = sum(1 for r in slice_rows if r["c4"] == 2)
    akt_gap = slice_rows[-1]["active_gap"]
    max_slice_gap = max(r["active_gap"] for r in slice_rows)
    akt_warn = akt_gap > thresh

    slice_net = sum(r["net_step"] for r in slice_rows)
    slice_cost = total_n * stake
    slice_roi = (slice_net / slice_cost * 100.0) if slice_cost > 0 else 0.0
    net_cls = "hl-green" if slice_net >= 0 else "hl-red"

    # Kafelki mapy
    cols_per_row = 30
    tiles_html = []
    for r in slice_rows:
        t5 = r["top5"]
        if is_quad:
            if r["c4"] == 4:
                t_cls, r_lbl = "t-cyan", "4/4★"
            elif r["c4"] == 3:
                t_cls, r_lbl = "t-red", "3/4"
            elif r["c4"] == 2:
                t_cls, r_lbl = "t-green", "2/4"
            elif r["is_warn"]:
                t_cls, r_lbl = "t-yellow", f"{r['c4']}/4"
            else:
                t_cls, r_lbl = "t-miss", f"{r['c4']}/4"
            nums_tip = f"{t5[0]:02d}-{t5[1]:02d}-{t5[2]:02d}-{t5[3]:02d}"
        else:
            if r["hit_33"]:
                t_cls, r_lbl = "t-cyan", "3/3★"
            elif r["hit_p12"]:
                t_cls, r_lbl = "t-red", "2/2"
            elif r["is_warn"]:
                t_cls, r_lbl = "t-yellow", f"{r['c2']}/2"
            elif r["hit_2p3"]:
                t_cls, r_lbl = "t-green", "2/3 (poboczne)"
            else:
                t_cls, r_lbl = "t-miss", f"{r['c2']}/2"
            nums_tip = f"{t5[0]:02d}-{t5[1]:02d} ({t5[2]:02d})"

        tip = (
            f"Los. #{r['target_id']} ({r['target_time']}) | "
            f"{nums_tip} | Wyn: {r_lbl} | Odst.: {'TRAF' if r['active_hit'] else r['active_gap']}"
        )
        tiles_html.append(f"<div class='tile {t_cls}' title='{tip}'></div>")

    # Wiersze tabeli
    next_top5 = res["next_top5"]
    next_odst_html = (
        f"<div class='odst-next'>NOWY</div><div class='odst-next-warn'>&#9888;akt:{akt_gap}</div>"
        if akt_warn
        else f"<div class='odst-next'>NOWY</div><div class='odst-next-sub'>akt:{akt_gap}</div>"
    )

    if is_quad:
        next_pills = "".join(f"<span class='pill pill-sm pill-next-tr'>{next_top5[i]:02d}</span>" for i in range(4))
        next_last = f"<span class='n45-next'>{next_top5[4]:02d}</span>"
        tri_hdr, odst_hdr, last_hdr = "Czwórka (#1 #2 #3 #4)", "Odst.4", "#5"
        th_w = ("20%", "42%", "13%", "14%", "11%")
    else:
        next_pills = (
            f"<span class='pair-grp'>"
            f"<span class='pill pill-next-tr'>{next_top5[0]:02d}</span>"
            f"<span class='pill pill-next-tr'>{next_top5[1]:02d}</span>"
            f"</span>"
            f"<span class='pill pill-next-aux'>{next_top5[2]:02d}</span>"
        )
        next_last = f"<span class='n45-next'>{next_top5[3]:02d}</span><span class='sep'>|</span><span class='n45-next'>{next_top5[4]:02d}</span>"
        tri_hdr, odst_hdr, last_hdr = "Dwójka | #3", "Odst.2", "#4|5"
        th_w = ("21%", "36%", "14%", "15%", "14%")

    rows_html = [
        f"<tr class='row-next'>"
        f"<td class='col-los'><div class='los-id' style='color:#7dd3fc;'>&#9654; {next_draw_id}</div>"
        f"<div class='los-tm'>{next_time_short}</div></td>"
        f"<td class='col-tri'><div class='tri-wrap'>{next_pills}</div></td>"
        f"<td class='col-wyn'><span class='badge b-next'>TYP</span></td>"
        f"<td class='col-odst'>{next_odst_html}</td>"
        f"<td class='col-45'>{next_last}</td>"
        f"</tr>"
    ]

    for idx in range(total_n - 1, -1, -1):
        r = slice_rows[idx]
        t5 = r["top5"]
        fl = r["flags"]

        if is_quad:
            if r["c4"] == 4:
                r_cls, w_html = "row-cyan", "<span class='badge b-cyan'>4/4&#9733;</span>"
            elif r["c4"] == 3:
                r_cls, w_html = "row-red", "<span class='badge b-red'>3/4</span>"
            elif r["c4"] == 2:
                r_cls, w_html = "row-green", "<span class='badge b-green'>2/4</span>"
            elif r["is_warn"]:
                r_cls, w_html = "row-yellow", f"<span class='wyn-yellow'>{r['c4']}/4</span>"
            else:
                r_cls, w_html = "row-norm", f"<span class='wyn-dim'>{r['c4']}/4</span>"

            pills_html = "".join(
                f"<span class='pill pill-sm {'pill-hit-tr-full' if (fl[i] and r['active_hit']) else ('pill-hit-tr-part' if fl[i] else 'pill-miss-tr')}'>{t5[i]:02d}</span>"
                for i in range(4)
            )
            last_html = f"<span class='{'n45-hit' if fl[4] else 'n45-dim'}'>{t5[4]:02d}</span>"
        else:
            if r["hit_33"]:
                r_cls, w_html = "row-cyan", "<span class='badge b-cyan'>3/3&#9733;</span>"
            elif r["hit_p12"]:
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

            c_p1 = "pill-hit-tr-full" if r["hit_p12"] else ("pill-hit-tr-part" if fl[0] else "pill-miss-tr")
            c_p2 = "pill-hit-tr-full" if r["hit_p12"] else ("pill-hit-tr-part" if fl[1] else "pill-miss-tr")
            c_p3 = "pill-hit-aux" if fl[2] else "pill-miss-aux"
            pills_html = (
                f"<span class='pair-grp'>"
                f"<span class='pill {c_p1}'>{t5[0]:02d}</span>"
                f"<span class='pill {c_p2}'>{t5[1]:02d}</span>"
                f"</span>"
                f"<span class='pill {c_p3}'>{t5[2]:02d}</span>"
            )
            last_html = (
                f"<span class='{'n45-hit' if fl[3] else 'n45-dim'}'>{t5[3]:02d}</span>"
                f"<span class='sep'>|</span>"
                f"<span class='{'n45-hit' if fl[4] else 'n45-dim'}'>{t5[4]:02d}</span>"
            )

        if r["active_hit"]:
            odst_html = "<span class='odst-traf'>TRAF</span>"
        elif r["is_warn"]:
            odst_html = f"<span class='odst-yellow'>&#9888;{r['active_gap']}</span>"
        else:
            odst_html = f"<span class='odst-num'>{r['active_gap']}</span>"

        rows_html.append(
            f"<tr class='{r_cls}'>"
            f"<td class='col-los'><div class='los-id'>{r['target_id']}</div>"
            f"<div class='los-tm'>{r['target_time']}</div></td>"
            f"<td class='col-tri'><div class='tri-wrap'>{pills_html}</div></td>"
            f"<td class='col-wyn'>{w_html}</td>"
            f"<td class='col-odst'>{odst_html}</td>"
            f"<td class='col-45'>{last_html}</td>"
            f"</tr>"
        )

        if idx > 0 and slice_rows[idx - 1]["session_id"] != r["session_id"]:
            prev_tm = slice_rows[idx - 1]["target_time"]
            rows_html.append(
                f"<tr class='row-night'><td colspan='5'>&#127769; PRZERWA NOCNA ({prev_tm} &#10140; {r['target_time']})</td></tr>"
            )

    rows_html.append("<tr class='spacer-row'><td colspan='5'></td></tr>")

    if is_quad:
        legend_html = (
            f"<span class='leg-item'><span class='leg-box' style='background:#22d3ee;'></span>4/4&#9733;</span>"
            f"<span class='leg-item'><span class='leg-box' style='background:#ef4444;'></span>3/4</span>"
            f"<span class='leg-item'><span class='leg-box' style='background:#16a34a;'></span>2/4 (zwrot)</span>"
            f"<span class='leg-item'><span class='leg-box' style='background:#facc15;'></span>Odst. &gt;{thresh}</span>"
        )
        summary_html = (
            f"Ost. <b>{total_n}</b> gier (Czwórka 2+/4): "
            f"<b class='hl-green'>{cnt_hit}/{total_n} ({cnt_hit/total_n*100:.1f}%)</b> "
            f"[4/4: <b class='hl-cyan'>{cnt_44}x</b>, 3/4: <b class='hl-red'>{cnt_34}x</b>, 2/4: {cnt_24}x] &bull; "
            f"Odst.: <b class='{'hl-yellow' if akt_warn else ''}'>akt. {akt_gap}</b> / max <b>{max_slice_gap}</b> &bull; "
            f"Bilans ({stake:.0f} zł): <b class='{net_cls}'>{slice_net:+.0f} zł ({slice_roi:+.1f}%)</b>"
        )
    else:
        legend_html = (
            f"<span class='leg-item'><span class='leg-box' style='background:#ef4444;'></span>2/2 (Główna dwójka)</span>"
            f"<span class='leg-item'><span class='leg-box' style='background:#22d3ee;'></span>3/3&#9733;</span>"
            f"<span class='leg-item'><span class='leg-box' style='background:#facc15;'></span>Odst. &gt;{thresh}</span>"
            f"<span class='leg-item'><span class='leg-box' style='background:#16a34a; opacity:0.8;'></span>Poboczne 2/3</span>"
        )
        summary_html = (
            f"Ost. <b>{total_n}</b> gier (Główna dwójka 2/2): "
            f"<b class='hl-red'>{cnt_hit}/{total_n} ({cnt_hit/total_n*100:.1f}%)</b> "
            f"[<b class='hl-cyan'>3/3: {cnt_33}x</b>, 2+/3: {cnt_2p3}x] &bull; "
            f"Odst.: <b class='{'hl-yellow' if akt_warn else ''}'>akt. {akt_gap}</b> / max <b>{max_slice_gap}</b> &bull; "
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
            body {{
                margin: 0;
                padding: 0;
                background-color: #0e1117;
                color: #e6edf3;
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            }}
            .app-frame {{ max-width: 720px; margin: 0 auto; padding: 2px; }}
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
            .hl-red {{ color: #f87171; }}
            .hl-green {{ color: #4ade80; }}
            .hl-yellow {{ color: #facc15; }}
            .hl-cyan {{ color: #22d3ee; }}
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
            }}
            .leg-item {{ display: inline-flex; align-items: center; gap: 5px; }}
            .leg-box {{ width: 10px; height: 10px; border-radius: 2px; display: inline-block; }}
            .grid {{ display: grid; grid-template-columns: repeat({cols_per_row}, minmax(0, 1fr)); gap: 3px; }}
            .tile {{ height: 16px; border-radius: 2px; background-color: #1f2738; }}
            .t-miss {{ background-color: #1f2738; }}
            .t-cyan {{ background-color: #22d3ee; box-shadow: 0 0 5px rgba(34,211,238,0.65); }}
            .t-red {{ background-color: #ef4444; box-shadow: 0 0 5px rgba(239,68,68,0.65); }}
            .t-yellow {{ background-color: #facc15; box-shadow: 0 0 4px rgba(250,204,21,0.55); }}
            .t-green {{ background-color: #16a34a; opacity: 0.85; }}

            .tbl-wrap {{
                background-color: #0e121b;
                border: 1px solid #242c3d;
                border-radius: 10px;
                overflow-y: auto;
                max-height: 640px;
            }}
            table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
            thead {{ position: sticky; top: 0; z-index: 10; background-color: #141926; border-bottom: 1px solid #2d3648; }}
            th {{ padding: 8px 2px; font-size: 11px; font-weight: 700; color: #facc15; text-align: center; }}
            th.th-los {{ width: {th_w[0]}; text-align: left; padding-left: 8px; }}
            th.th-tri {{ width: {th_w[1]}; }}
            th.th-wyn {{ width: {th_w[2]}; }}
            th.th-odst {{ width: {th_w[3]}; }}
            th.th-45 {{ width: {th_w[4]}; }}

            tbody tr {{ border-bottom: 1px solid #1b2130; }}
            tr.spacer-row {{ border: none; }}
            tr.spacer-row td {{ height: 74px; padding: 0; background: transparent; }}

            td {{ padding: 6px 2px; text-align: center; vertical-align: middle; }}
            td.col-los {{ text-align: left; padding-left: 7px; }}
            .los-id {{ font-size: 11.5px; font-weight: 700; color: #f1f5f9; line-height: 1.15; }}
            .los-tm {{ font-size: 10px; color: #7c8798; line-height: 1.25; }}

            tr.row-norm {{ background-color: #0f131d; }}
            tr.row-next {{ background: linear-gradient(90deg, rgba(0,170,255,0.18) 0%, rgba(17,24,39,0.95) 100%); border-left: 3px solid #00aaff; border-bottom: 1px solid #2b456b; }}
            tr.row-cyan {{ background: linear-gradient(90deg, rgba(6,182,212,0.34) 0%, rgba(14,74,95,0.18) 100%); border-left: 3px solid #22d3ee; }}
            tr.row-red {{ background: linear-gradient(90deg, rgba(220,38,38,0.40) 0%, rgba(100,20,24,0.22) 100%); border-left: 3px solid #ef4444; }}
            tr.row-yellow {{ background: linear-gradient(90deg, rgba(202,138,4,0.34) 0%, rgba(113,63,18,0.18) 100%); border-left: 3px solid #facc15; }}
            tr.row-green {{ background: linear-gradient(90deg, rgba(22,101,52,0.30) 0%, rgba(14,48,32,0.16) 100%); border-left: 3px solid #16a34a; }}
            tr.row-night td {{ background-color: #1c1630; color: #c4b5fd; font-size: 10.5px; font-weight: 600; padding: 4px 6px; }}

            .tri-wrap {{ display: inline-flex; align-items: center; justify-content: center; gap: 4px; }}
            .pair-grp {{ display: inline-flex; gap: 3px; padding-right: 5px; border-right: 1px dashed #475569; }}
            .pill {{ display: inline-flex; align-items: center; justify-content: center; min-width: 28px; height: 22px; padding: 0 3px; border-radius: 5px; font-size: 11.5px; font-weight: 700; font-variant-numeric: tabular-nums; }}
            .pill-sm {{ min-width: 23px; height: 21px; padding: 0 2px; font-size: 10.5px; }}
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
                <div class="legend">{legend_html}</div>
                <div class="grid">{''.join(tiles_html)}</div>
            </div>
            <div class="tbl-wrap">
                <table>
                    <thead>
                        <tr>
                            <th class="th-los">Los.</th>
                            <th class="th-tri">{tri_hdr}</th>
                            <th class="th-wyn">Wyn.</th>
                            <th class="th-odst">{odst_hdr}</th>
                            <th class="th-45">{last_hdr}</th>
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
    components.html(full_html, height=78 + 54 + n_grid_rows * 19 + 665, scrolling=False)


# =====================================================================
# POBRANIE DANYCH I URUCHOMIENIE STAŁEJ TAKTYKI
# =====================================================================
top_l, top_r = st.columns([0.74, 0.26], vertical_alignment="center")
with top_r:
    if st.button("🔄 Odśwież losowania", use_container_width=True, type="primary", key="btn_refresh_main"):
        st.cache_data.clear()
        st.rerun()

df, status_msg = fetch_keno_full_history(target_draws=1500)

with top_l:
    st.markdown("### 🎯 Keno 1500 — Stała Taktyka")
    st.caption(status_msg)

if df.empty:
    st.error(status_msg)
    st.stop()

data = precompute_matrices(df)
last_draw = df.iloc[-1]
next_draw_id = int(last_draw["nr_int"]) + 1
next_dt, next_time_label, is_night_pause = compute_next_draw_datetime(
    last_draw["draw_date"], last_draw["draw_time"]
)
next_time_short = next_dt.strftime("%H:%M") if next_dt is not None else "--:--"

# Domyślne ustawienia stałe (w pełni powtarzalne przy każdym wejściu / odświeżeniu)
STAKE_DEFAULT = 2.0
locked_res = evaluate_model_history(data, CONSENSUS_WINDOWS, stake=STAKE_DEFAULT)
agree_cnt, _, agree_total, per_win_notes = compute_window_agreement(
    data,
    (locked_res["next_top5"][0], locked_res["next_top5"][1]),
    locked_res["next_meta"]["active_windows"],
)

# =====================================================================
# 3 PRZEJRZYSTE ZAKŁADKI: SZYBKA DECYZJA | LABORATORIUM | TABELA 1500
# =====================================================================
tab_decision, tab_lab, tab_1500 = st.tabs([
    "🎯 1. Szybka Decyzja (3 min)",
    "🔬 2. Laboratorium i Bilans",
    "📋 3. Tabela 1500 Losowań",
])

# ---------------------------------------------------------------------
# ZAKŁADKA 1: SZYBKA DECYZJA — ZERO ZMIANY TAKTYKI, JEDEN SPÓJNY WERDYKT
# ---------------------------------------------------------------------
with tab_decision:
    render_decision_hero(
        res=locked_res,
        next_draw_id=next_draw_id,
        next_dt=next_dt,
        next_time_label=next_time_label,
        is_night_pause=is_night_pause,
        agree_cnt=agree_cnt,
        agree_total=agree_total,
        alert_thresh_2=10,
        stake=STAKE_DEFAULT,
    )

    c_v1, c_v2, c_v3 = st.columns([1.2, 0.9, 0.65], vertical_alignment="bottom")
    with c_v1:
        view_mode = st.radio(
            "Podgląd mapy i tabeli:",
            options=["pair2", "quad"],
            index=0,
            horizontal=True,
            format_func=lambda m: "🔴 Główna Dwójka 2/2" if m == "pair2" else "🔵 Wariant 4L (2+/4)",
            key="locked_view_mode",
        )
    with c_v2:
        n_games_show = st.selectbox(
            "Zakres mapy:",
            options=[100, 200, 300, 500],
            index=2,
            format_func=lambda x: f"Ost. {x} gier",
            key="locked_ngames",
        )
    with c_v3:
        if st.button("🔄 Odśwież", use_container_width=True, key="btn_refresh_tab1"):
            st.cache_data.clear()
            st.rerun()

    with st.expander("⚙️ Progi żółtego alertu i zgodność okien Z5–Z9", expanded=False):
        ac1, ac2 = st.columns(2)
        with ac1:
            alert_2 = int(st.number_input("Żółty alert 2/2 (powyżej pudeł):", min_value=5, max_value=30, value=10, step=1))
        with ac2:
            alert_4 = int(st.number_input("Żółty alert 4L (powyżej pudeł):", min_value=2, max_value=15, value=6, step=1))
        st.caption(
            f"Ostatnie losowanie **#{last_draw['draw_id']}** ({last_draw['draw_time']}): "
            + ", ".join(f"{n:02d}" for n in last_draw["numbers_list"])
        )
        st.caption("Wskazania składowych okien: " + " | ".join(per_win_notes))

    render_heatmap_and_table(
        res=locked_res,
        view_mode=view_mode,
        alert_2=alert_2,
        alert_4=alert_4,
        n_games=int(n_games_show),
        next_draw_id=next_draw_id,
        next_time_short=next_time_short,
        stake=STAKE_DEFAULT,
    )

# ---------------------------------------------------------------------
# ZAKŁADKA 2: LABORATORIUM (DIAGNOSTYKA BEZ ZMIENIANIA TAKTYKI GŁÓWNEJ)
# ---------------------------------------------------------------------
with tab_lab:
    st.subheader("🔬 Diagnostyka Stałej Taktyki vs Pojedyncze Zakresy (Z3..Z25)")
    st.caption(
        "Wszystkie obliczenia w tej zakładce służą wyłącznie do weryfikacji po godzinach "
        "i **nie zmieniają** głównego typu w Zakładce 1."
    )

    lab_stake = float(
        st.number_input("Stawka symulacji bilansu (zł / losowanie):", min_value=2.0, max_value=20.0, value=2.0, step=2.0)
    )
    locked_lab = evaluate_model_history(data, CONSENSUS_WINDOWS, stake=lab_stake)

    # Tabela 1: Szczegóły stałej taktyki (pary #1+#2, #1+#3, #2+#3, 3/3, 4L)
    st.markdown("#### 1. Rozbicie wyników Stałej Taktyki (Z5–Z9)")
    g_p12 = locked_lab["gap_p12"]
    g_p13 = locked_lab["gap_p13"]
    g_p23 = locked_lab["gap_p23"]
    g_33 = locked_lab["gap_33"]
    g_2p4 = locked_lab["gap_2p4"]

    df_breakdown = pd.DataFrame([
        {
            "Zestaw": "Główna Dwójka (#1+#2)",
            "Skuteczność": f"{locked_lab['pct_p12']:.2f}%",
            "Losowo": f"{PROB_2_2_T1:.2f}%",
            "Serie ≤10 los.": f"{g_p12['pct_within_10']:.1f}%",
            "Akt. odst.": g_p12["current_gap"],
            "Śr. odst.": fmt_opt(g_p12["avg_gap"]),
            "Max odst.": g_p12["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g_p12["last_gaps"])) or "-",
        },
        {
            "Zestaw": "Para #1+#3",
            "Skuteczność": f"{locked_lab['pct_p13']:.2f}%",
            "Losowo": f"{PROB_2_2_T1:.2f}%",
            "Serie ≤10 los.": f"{g_p13['pct_within_10']:.1f}%",
            "Akt. odst.": g_p13["current_gap"],
            "Śr. odst.": fmt_opt(g_p13["avg_gap"]),
            "Max odst.": g_p13["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g_p13["last_gaps"])) or "-",
        },
        {
            "Zestaw": "Para #2+#3",
            "Skuteczność": f"{locked_lab['pct_p23']:.2f}%",
            "Losowo": f"{PROB_2_2_T1:.2f}%",
            "Serie ≤10 los.": f"{g_p23['pct_within_10']:.1f}%",
            "Akt. odst.": g_p23["current_gap"],
            "Śr. odst.": fmt_opt(g_p23["avg_gap"]),
            "Max odst.": g_p23["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g_p23["last_gaps"])) or "-",
        },
        {
            "Zestaw": "Czwórka 2+/4 (#1..#4)",
            "Skuteczność": f"{locked_lab['pct_2p4']:.2f}%",
            "Losowo": f"{PROB_2PLUS4_T1:.2f}%",
            "Serie ≤10 los.": f"{g_2p4['pct_within_10']:.1f}%",
            "Akt. odst.": g_2p4["current_gap"],
            "Śr. odst.": fmt_opt(g_2p4["avg_gap"]),
            "Max odst.": g_2p4["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g_2p4["last_gaps"])) or "-",
        },
        {
            "Zestaw": "Trójka 3/3 (#1..#3)",
            "Skuteczność": f"{locked_lab['pct_33']:.2f}%",
            "Losowo": f"{PROB_3_3_T1:.2f}%",
            "Serie ≤10 los.": f"{g_33['pct_within_10']:.1f}%",
            "Akt. odst.": g_33["current_gap"],
            "Śr. odst.": fmt_opt(g_33["avg_gap"]),
            "Max odst.": g_33["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g_33["last_gaps"])) or "-",
        },
    ])
    st.dataframe(df_breakdown, hide_index=True, use_container_width=True)

    # Wykres: Krzywa kapitału netto dla stałej taktyki
    eq_log = locked_lab["log"]
    if len(eq_log) >= 2:
        cum2 = cum3 = cum4 = 0.0
        eq_rows = []
        for idx_s, r in enumerate(eq_log, start=1):
            cum2 += payout_for_hits(r["c2"], KENO_PAYOUT_MULT_2, lab_stake) - lab_stake
            cum3 += payout_for_hits(r["c3"], KENO_PAYOUT_MULT_3, lab_stake) - lab_stake
            cum4 += payout_for_hits(r["c4"], KENO_PAYOUT_MULT_4, lab_stake) - lab_stake
            eq_rows.append({"Gra": idx_s, "2 liczby (2/2)": cum2, "3 liczby": cum3, "4 liczby": cum4})

        st.markdown(
            f"#### 2. Krzywa kapitału Stałej Taktyki (stawka {lab_stake:.0f} zł) — "
            f"2L: **{locked_lab['fin_2']['net']:+.0f} zł** ({locked_lab['fin_2']['roi']:+.1f}%) | "
            f"3L: **{locked_lab['fin_3']['net']:+.0f} zł** | "
            f"4L: **{locked_lab['fin_4']['net']:+.0f} zł**"
        )
        df_eq = pd.DataFrame(eq_rows).melt(id_vars=["Gra"], var_name="Typ gry", value_name="Bilans (zł)")
        eq_chart = (
            alt.Chart(df_eq)
            .mark_line(strokeWidth=2)
            .encode(
                x=alt.X("Gra:Q", title="Kolejna sprawdzona gra"),
                y=alt.Y("Bilans (zł):Q", title="Bilans skumulowany (zł)"),
                color=alt.Color(
                    "Typ gry:N",
                    scale=alt.Scale(
                        domain=["2 liczby (2/2)", "3 liczby", "4 liczby"],
                        range=["#ef4444", "#38bdf8", "#4ade80"],
                    ),
                    legend=alt.Legend(orient="top", title=None),
                ),
                tooltip=["Gra:Q", "Typ gry:N", alt.Tooltip("Bilans (zł):Q", format="+.0f")],
            )
        )
        z_rule = alt.Chart(pd.DataFrame({"y": [0]})).mark_rule(strokeDash=[4, 4], color="#94a3b8").encode(y="y:Q")
        st.altair_chart((eq_chart + z_rule).properties(height=260), use_container_width=True)

    # Tabela 2: Porównanie stałego konsensusu z pojedynczymi oknami Z3..Z25
    st.markdown("#### 3. Porównanie Stałego Konsensusu (Z5–Z9) z pojedynczymi oknami Z3..Z25")
    comp_rows = [{
        "Model": "★ STAŁY Z5–Z9",
        "Próby": locked_lab["trials"],
        "% 2/2": round(locked_lab["pct_p12"], 2),
        "Serie ≤10": round(locked_lab["gap_p12"]["pct_within_10"], 1),
        "Akt. odst.": locked_lab["gap_p12"]["current_gap"],
        "Max odst.": locked_lab["gap_p12"]["max_gap"],
        "% 2+/4": round(locked_lab["pct_2p4"], 2),
        "Bilans 2L": round(locked_lab["fin_2"]["net"], 0),
        "Typ 2/2": f"{locked_lab['next_top5'][0]:02d}, {locked_lab['next_top5'][1]:02d}",
    }]
    for w in LAB_WINDOWS:
        r_w = evaluate_model_history(data, (w,), stake=lab_stake)
        comp_rows.append({
            "Model": f"Z{w}",
            "Próby": r_w["trials"],
            "% 2/2": round(r_w["pct_p12"], 2),
            "Serie ≤10": round(r_w["gap_p12"]["pct_within_10"], 1),
            "Akt. odst.": r_w["gap_p12"]["current_gap"],
            "Max odst.": r_w["gap_p12"]["max_gap"],
            "% 2+/4": round(r_w["pct_2p4"], 2),
            "Bilans 2L": round(r_w["fin_2"]["net"], 0),
            "Typ 2/2": f"{r_w['next_top5'][0]:02d}, {r_w['next_top5'][1]:02d}",
        })

    df_comp = pd.DataFrame(comp_rows)

    def hl_locked(row):
        if row["Model"].startswith("★"):
            return ["background-color: rgba(14, 165, 233, 0.22); font-weight: bold;"] * len(row)
        return [""] * len(row)

    st.dataframe(
        df_comp.style.apply(hl_locked, axis=1),
        hide_index=True,
        use_container_width=True,
        height=495,
        column_config={
            "% 2/2": st.column_config.NumberColumn("% 2/2", format="%.2f%%"),
            "Serie ≤10": st.column_config.NumberColumn("≤10 los.", format="%.1f%%"),
            "% 2+/4": st.column_config.NumberColumn("% 2+/4", format="%.2f%%"),
            "Bilans 2L": st.column_config.NumberColumn("Bilans 2L", format="%+.0f zł"),
        },
    )

# ---------------------------------------------------------------------
# ZAKŁADKA 3: TABELA 1500 LOSOWAŃ (PRZYPIĘTY CZAS + SZYBKIE ODŚWIEŻANIE)
# ---------------------------------------------------------------------
with tab_1500:
    t3_h1, t3_h2 = st.columns([0.74, 0.26], vertical_alignment="center")
    with t3_h1:
        st.subheader(f"📋 Archiwum Losowań Keno ({len(df)} losowań)")
    with t3_h2:
        if st.button("🔄 Odśwież", use_container_width=True, key="btn_refresh_tab3"):
            st.cache_data.clear()
            st.rerun()

    st.caption(
        "⬜ **Kwadrat**: powtórka w T+1 | 🔴 **Kółko**: trafienie z T-1 | "
        "🌙 **Fioletowy pasek**: przerwa nocna 23:54➔06:30"
    )

    tc1, tc2, tc3 = st.columns([1.2, 0.8, 0.7], vertical_alignment="center")
    with tc1:
        view_options = sorted(list(set([v for v in [100, 300, 500, 1000, len(df)] if v <= len(df)])))
        default_v_idx = view_options.index(300) if 300 in view_options else 0
        rows_to_show = st.radio(
            "Wiersze:",
            options=view_options,
            index=default_v_idx,
            horizontal=True,
            format_func=lambda x: f"Wszystkie ({x})" if x == len(df) else f"Ost. {x}",
        )
    with tc2:
        compact_t1500 = st.toggle("📱 Przypięty Czas (bez Data)", value=True, key="t1500_compact")
    with tc3:
        export_cols = ["draw_id", "draw_date", "draw_time", "session_id", "night_break_before"] + [
            f"pos_{i}" for i in range(1, 21)
        ]
        csv_bytes = df[export_cols].iloc[::-1].to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label=f"⬇️ CSV ({len(df)})",
            data=csv_bytes,
            file_name=f"keno_{len(df)}_losowan.csv",
            mime="text/csv",
            use_container_width=True,
        )

    df_view = df.tail(rows_to_show).reset_index(drop=True)
    total_rows = len(df_view)
    headers_cols_html = "".join(f"<th class='c-pos'>{col_i}</th>" for col_i in range(1, 21))

    if compact_t1500:
        left_headers_html = "<th class='sticky-col' style='min-width:52px;'>Czas<br><span style='font-size:9px;color:#7c8698;'>Nr</span></th>"
        total_colspan = 21
    else:
        left_headers_html = (
            "<th class='sticky-col' style='min-width:50px;'>Czas</th>"
            "<th style='min-width:68px;'>Nr</th>"
            "<th style='min-width:68px;'>Data</th>"
        )
        total_colspan = 23

    table_rows_html = []
    for idx in range(total_rows - 1, -1, -1):
        row = df_view.iloc[idx]
        d_id, d_date, d_time, sess_id = str(row["draw_id"]), row["draw_date"], row["draw_time"], row["session_id"]
        nums = row["numbers_list"]

        next_set = (
            df_view.iloc[idx + 1]["numbers_set"]
            if (idx + 1 < total_rows and df_view.iloc[idx + 1]["session_id"] == sess_id)
            else set()
        )
        prev_set = (
            df_view.iloc[idx - 1]["numbers_set"]
            if (idx - 1 >= 0 and df_view.iloc[idx - 1]["session_id"] == sess_id)
            else set()
        )

        cells_html = []
        for n in nums:
            is_src, is_hit = (n in next_set), (n in prev_set)
            if is_src and is_hit:
                cells_html.append(f"<td><span class='sq'><span class='ci-in'>{n:02d}</span></span></td>")
            elif is_src:
                cells_html.append(f"<td><span class='sq-only'>{n:02d}</span></td>")
            elif is_hit:
                cells_html.append(f"<td><span class='ci-only'>{n:02d}</span></td>")
            else:
                cells_html.append(f"<td><span class='dim'>{n:02d}</span></td>")

        if compact_t1500:
            short_id = d_id[-4:] if len(d_id) >= 4 else d_id
            left_cells_html = (
                f"<td class='sticky-col' title='#{d_id} ({d_date})'>"
                f"<div class='st-tm'>{d_time}</div><div class='st-id'>#{short_id}</div></td>"
            )
        else:
            left_cells_html = (
                f"<td class='sticky-col'><span class='st-tm'>{d_time}</span></td>"
                f"<td class='c-id'>{d_id}</td>"
                f"<td class='c-dt'>{d_date}</td>"
            )

        table_rows_html.append(f"<tr>{left_cells_html}{''.join(cells_html)}</tr>")

        if row["night_break_before"] and idx > 0:
            prev_row_time = df_view.iloc[idx - 1]["draw_time"]
            table_rows_html.append(
                f"<tr class='night-row'>"
                f"<td colspan='{total_colspan}'>&#127769; PRZERWA NOCNA ({prev_row_time} &#10140; {d_time}) — {d_date}</td>"
                f"</tr>"
            )

    table_rows_html.append(f"<tr class='spacer-row'><td colspan='{total_colspan}'></td></tr>")

    full_html_1500 = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <style>
            body {{ margin: 0; padding: 0; background-color: #0e1117; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
            .table-container {{ max-height: 660px; overflow-y: auto; overflow-x: auto; border: 1px solid #333945; border-radius: 8px; }}
            table {{ width: 100%; border-collapse: separate; border-spacing: 0; }}
            thead th {{ position: sticky; top: 0; background-color: #161922; z-index: 10; border-bottom: 2px solid #333945; padding: 6px 4px; text-align: left; color: #e6e6e6; font-size: 11px; }}
            thead th.sticky-col {{ left: 0; z-index: 25; background-color: #161922; border-right: 2px solid #333945; text-align: center; }}
            tbody td.sticky-col {{ position: sticky; left: 0; z-index: 5; background-color: #121620; border-right: 2px solid #2e3545; padding: 3px 5px; text-align: center; white-space: nowrap; }}
            .st-tm {{ color: #f1f5f9; font-weight: 700; font-size: 11px; line-height: 1.15; }}
            .st-id {{ color: #7c8698; font-size: 9px; line-height: 1.1; }}
            th.c-pos {{ text-align: center; color: #4da6ff; min-width: 30px; border-right: 1px solid #2a2e39; }}
            td {{ padding: 3px 2px; text-align: center; border-right: 1px solid #20242e; border-bottom: 1px solid #232731; }}
            td.c-id {{ padding: 5px 6px; text-align: left; font-weight: bold; color: #ffffff; white-space: nowrap; font-size: 11px; }}
            td.c-dt {{ padding: 5px 4px; text-align: left; color: #7c8698; white-space: nowrap; font-size: 10px; }}
            .dim {{ color: #a8b0c0; font-size: 11px; }}
            .sq {{ display:inline-flex; align-items:center; justify-content:center; width:26px; height:26px; border:2px solid #ffffff; border-radius:4px; box-sizing:border-box; }}
            .ci-in {{ display:inline-flex; align-items:center; justify-content:center; width:20px; height:20px; border:2px solid #ff3333; border-radius:50%; background:rgba(255,51,51,0.3); color:#ff5555; font-weight:bold; font-size:11px; box-sizing:border-box; }}
            .sq-only {{ display:inline-flex; align-items:center; justify-content:center; width:26px; height:26px; border:2px solid #ffffff; border-radius:4px; background:rgba(255,255,255,0.08); color:#ffffff; font-weight:bold; font-size:11px; box-sizing:border-box; }}
            .ci-only {{ display:inline-flex; align-items:center; justify-content:center; width:24px; height:24px; border:2px solid #ff3333; border-radius:50%; background:rgba(255,51,51,0.25); color:#ff5555; font-weight:bold; font-size:11px; box-sizing:border-box; }}
            tr.night-row td {{ background-color: #211938; color: #c7a6ff; font-weight: 600; font-size: 11px; padding: 6px; text-align: left; padding-left: 10px; border-top: 1px solid #593ea8; border-bottom: 1px solid #593ea8; }}
            tr.spacer-row td {{ height: 74px; border: none; background: transparent; }}
        </style>
    </head>
    <body>
        <div class="table-container">
            <table>
                <thead>
                    <tr>
                        {left_headers_html}
                        {headers_cols_html}
                    </tr>
                </thead>
                <tbody>{''.join(table_rows_html)}</tbody>
            </table>
        </div>
    </body>
    </html>
    """
    components.html(full_html_1500, height=680, scrolling=False)

st.markdown("<div style='height: 84px;'></div>", unsafe_allow_html=True)
