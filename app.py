import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import requests
from bs4 import BeautifulSoup
import re
import datetime

st.set_page_config(page_title="Panel Analityczny Keno 1500 + Algorytm 2/2 i 3/3", layout="wide")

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
    """Konwertuje 'HH:MM' na liczbę minut od północy."""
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
    """Wyznacza godzinę kolejnego losowania z uwzględnieniem przerwy 23:54 -> 06:30."""
    mins = parse_time_to_minutes(last_time_str)
    if mins is None:
        return "--:--"
    if mins >= SESSION_END_MIN:
        return "06:30 (następny dzień — po przerwie nocnej 23:54➔06:30)"
    if mins < SESSION_START_MIN:
        return "06:30 (start sesji dziennej)"
    next_mins = mins + 4
    if next_mins > SESSION_END_MIN:
        return "06:30 (następny dzień — po przerwie nocnej 23:54➔06:30)"
    return f"{next_mins // 60:02d}:{next_mins % 60:02d}"


def assign_sessions_and_night_breaks(df: pd.DataFrame) -> pd.DataFrame:
    """
    Oznacza sesje dzienne (06:30 - 23:54) oraz wykrywa przerwę nocną po 23:54 do 06:30.
    """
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
        # Wykrycie przeskoku dnia lub przerwy nocnej (23:54 -> 06:30)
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

    # Strona główna + do 10 dni wstecz (ok. 262 losowania/dzień => >2500 losowań w zapasie)
    url_plan = [("https://wynikikeno.pl/", "")]
    for days_back in range(0, 10):
        target_date = now - datetime.timedelta(days=days_back)
        formatted_date = target_date.strftime("%d-%m-%Y")
        url_plan.append((f"https://wynikikeno.pl/losowanie/{formatted_date}", formatted_date))

    for url, page_date in url_plan:
        # Pobieramy niewielki zapas (+40) przed końcowym sortowaniem, żeby mieć pełne 1500 losowań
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

                # Jeśli rekord już był ze strony głównej bez daty, uzupełniamy jego datę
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

        # Ograniczenie do ostatnich target_draws (1500) losowań chronologicznie
        if len(df) > target_draws:
            df = df.tail(target_draws).reset_index(drop=True)

        df = df.drop(columns=["nr_int"])
        df = assign_sessions_and_night_breaks(df)
        n_sessions = int(df["session_id"].nunique())
        return df, f"🟢 Załadowano {len(df)} losowań Keno ({n_sessions} sesji dziennych, przerwy 23:54➔06:30 wykryte)"

    return pd.DataFrame(), "Nie udało się pobrać danych archiwalnych ze strony wynikikeno.pl."


# =====================================================================
# SILNIK ALGORYTMU (SZYBKI BACKTEST KROCZĄCY DLA OKIEN 3..25)
# =====================================================================
def precompute_matrices(df: pd.DataFrame, respect_night_break: bool):
    """
    Buduje macierze NumPy i sumy prefiksowe umożliwiające błyskawiczny
    backtest wszystkich zakresów bez wycieku danych.
    """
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

    # Sumy prefiksowe:
    # prefix_num[k] = suma num_present[0..k-1]
    # prefix_pos_hit[k] = suma pos_hit_next[0..k-1]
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


def predict_top3_at_step(t: int, window: int, strategy: str, data: dict):
    """
    Wyznacza Top 3 liczby na podstawie wyłącznie okna [t - window + 1 .. t].
    Zwraca: (top3_numbers, details_list)
    """
    start = t - window + 1
    # Częstotliwość wszystkich 70 liczb w oknie [start .. t]
    freq_70 = data["prefix_num"][t + 1] - data["prefix_num"][start]

    if strategy == "hot":
        # Strategia 3: Najczęstsze liczby w oknie W (remisy: świeżość wystąpienia)
        # Sprawdzamy obecność w t i t-1 jako tie-breaker
        in_t = data["num_present"][t]
        in_t_prev = data["num_present"][t - 1] if t >= 1 else np.zeros(71, dtype=np.int16)
        nums = np.arange(1, 71)
        scores = freq_70[1:71] * 100.0 + in_t[1:71] * 10.0 + in_t_prev[1:71] * 2.0
        # Sortowanie malejąco po score (stabilne)
        order = np.argsort(-scores, kind="mergesort")
        top3 = [int(nums[idx]) for idx in order[:3]]
        details = [
            {
                "ball": int(nums[idx]),
                "pos": None,
                "pos_hits": None,
                "freq": int(freq_70[nums[idx]]),
                "score": float(scores[idx]),
            }
            for idx in order[:3]
        ]
        return top3, details

    # Przejścia T+1 w oknie [start .. t] to indeksy k in [start .. t-1]
    # (bo przejście k -> k+1 dla k=t-1 weryfikuje się w losowaniu t, więc jest już znane w chwili t!)
    pos_hits = data["prefix_pos_hit"][t] - data["prefix_pos_hit"][start]
    balls_t = data["pos_matrix"][t]            # 20 liczb z losowania t
    ball_freqs = freq_70[balls_t]              # ile razy te liczby padły w oknie W
    last_trans_hit = data["pos_hit_next"][t - 1] if t >= 1 else np.zeros(20, dtype=np.int16)

    if strategy == "pure_pos":
        # Strategia 2: Czyste Pozycje T+1 (jak w oryginalnym pliku)
        scores = pos_hits.astype(np.float64)
        order = np.argsort(-scores, kind="mergesort")
    else:
        # Strategia 1 (Hybryda): Pozycje T+1 + rozstrzyganie remisów częstotliwością i świeżością
        # Szczególnie skuteczne dla krótkich zakresów (W = 3, 4, 5)
        scores = (
            pos_hits.astype(np.float64) * 100.0
            + ball_freqs.astype(np.float64) * 10.0
            + last_trans_hit.astype(np.float64) * 3.0
        )
        order = np.argsort(-scores, kind="mergesort")

    top3 = [int(balls_t[p]) for p in order[:3]]
    details = [
        {
            "ball": int(balls_t[p]),
            "pos": int(p + 1),
            "pos_hits": int(pos_hits[p]),
            "freq": int(ball_freqs[p]),
            "score": float(scores[p]),
        }
        for p in order[:3]
    ]
    return top3, details


def compute_gap_stats(hit_trial_indices: list, total_trials: int) -> dict:
    """
    Oblicza szczegółowe statystyki odstępów od trafień:
    - aktualny odstęp (ile sprawdzonych losowań bez trafienia od ostatniego),
    - średni odstęp, mediana, min, max, lista ostatnich 10 odstępów.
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
    Przeprowadza pełny backtest od początku losowań dla wszystkich zakresów W.
    Weryfikuje T+1 oraz T+1 lub T+2 (2 kolejne losowania) dla 2/2 i 3/3.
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

        events_log = []

        # Przechodzimy od początku losowań (od t = w - 1 aż do t = n - 2)
        for t in range(w - 1, n - 1):
            # Jeśli okno ma się mieścić wyłącznie w jednej sesji dziennej (bez przerwy nocnej)
            if respect_night_break and strict_session_window:
                if sessions[t - w + 1] != sessions[t]:
                    continue

            # Sprawdzenie, czy T+1 jest w tej samej sesji dziennej (nie przechodzi przez 23:54 -> 06:30)
            valid_t1 = (not respect_night_break) or (sessions[t] == sessions[t + 1])
            if not valid_t1:
                continue

            top3, _ = predict_top3_at_step(t, w, strategy, data)
            p1, p2, p3 = top3[0], top3[1], top3[2]

            next_set_1 = sets_list[t + 1]
            c2_t1 = int(p1 in next_set_1) + int(p2 in next_set_1)
            c3_t1 = c2_t1 + int(p3 in next_set_1)

            hit_2_2_t1 = (c2_t1 == 2)
            hit_3_3_t1 = (c3_t1 == 3)

            if hit_2_2_t1:
                hits_2_2_t1_idx.append(trials_t1)
            if hit_3_3_t1:
                hits_3_3_t1_idx.append(trials_t1)

            # Sprawdzenie na 2 kolejne losowania (T+1 oraz T+2)
            hit_2_2_t2 = False
            hit_3_3_t2 = False
            c2_t2_single = None
            has_t2 = (t + 2 < n) and ((not respect_night_break) or (sessions[t] == sessions[t + 2]))

            if has_t2:
                next_set_2 = sets_list[t + 2]
                c2_t2_single = int(p1 in next_set_2) + int(p2 in next_set_2)
                c3_t2_single = c2_t2_single + int(p3 in next_set_2)

                # Realna gra na 2 kolejne losowania: trafienie 2/2 w T+1 LUB 2/2 w T+2
                hit_2_2_t2 = hit_2_2_t1 or (c2_t2_single == 2)
                hit_3_3_t2 = hit_3_3_t1 or (c3_t2_single == 3)

                # Trafienie sumaryczne w 2 losowaniach (T+1 U T+2)
                union_12 = next_set_1 | next_set_2
                if (p1 in union_12) and (p2 in union_12):
                    hits_2_2_union_t2 += 1

                if hit_2_2_t2:
                    hits_2_2_t2_idx.append(trials_t2)
                if hit_3_3_t2:
                    hits_3_3_t2_idx.append(trials_t2)

                trials_t2 += 1

            # Zapisujemy zdarzenie do dziennika trafień (dla podglądu historii)
            if hit_2_2_t1 or hit_3_3_t1 or hit_2_2_t2 or hit_3_3_t2:
                events_log.append({
                    "trial_idx": trials_t1,
                    "src_draw_id": data["ids"][t],
                    "src_time": data["times"][t],
                    "src_date": data["dates"][t],
                    "target_t1_id": data["ids"][t + 1],
                    "target_t1_time": data["times"][t + 1],
                    "typ_2": f"{p1:02d}, {p2:02d}",
                    "typ_3": f"{p1:02d}, {p2:02d}, {p3:02d}",
                    "hit_2_2_t1": hit_2_2_t1,
                    "hit_3_3_t1": hit_3_3_t1,
                    "hit_2_2_t2": hit_2_2_t2,
                    "hit_3_3_t2": hit_3_3_t2,
                })

            trials_t1 += 1

        # Predykcja na KOLEJNE (przyszłe) losowanie dla zakresu w (stan na t = n - 1)
        next_top3, next_details = predict_top3_at_step(n - 1, w, strategy, data)

        pct_2_2_t1 = (len(hits_2_2_t1_idx) / trials_t1 * 100.0) if trials_t1 > 0 else 0.0
        pct_3_3_t1 = (len(hits_3_3_t1_idx) / trials_t1 * 100.0) if trials_t1 > 0 else 0.0
        pct_2_2_t2 = (len(hits_2_2_t2_idx) / trials_t2 * 100.0) if trials_t2 > 0 else 0.0
        pct_3_3_t2 = (len(hits_3_3_t2_idx) / trials_t2 * 100.0) if trials_t2 > 0 else 0.0
        pct_union_t2 = (hits_2_2_union_t2 / trials_t2 * 100.0) if trials_t2 > 0 else 0.0

        gap_2_2_t1 = compute_gap_stats(hits_2_2_t1_idx, trials_t1)
        gap_3_3_t1 = compute_gap_stats(hits_3_3_t1_idx, trials_t1)
        gap_2_2_t2 = compute_gap_stats(hits_2_2_t2_idx, trials_t2)
        gap_3_3_t2 = compute_gap_stats(hits_3_3_t2_idx, trials_t2)

        # Wskaźniki złożone (3/3 jest ~3.78x rzadsze od 2/2, więc nadajemy mu wagę 3.5)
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
            "Typ Top 2": f"{next_top3[0]:02d}, {next_top3[1]:02d}",
            "Typ Top 3": f"{next_top3[0]:02d}, {next_top3[1]:02d}, {next_top3[2]:02d}",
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
            "next_top3": next_top3,
            "next_details": next_details,
            "events_log": events_log,
            "score_t1": score_t1,
            "score_t2": score_t2,
        }

    df_summary = pd.DataFrame(summary_rows)
    return df_summary, detailed_by_window


# =====================================================================
# POBRANIE DANYCH I NAGŁÓWEK APLIKACJI
# =====================================================================
st.title("🎯 Panel Analityczny Keno 1500 — Algorytm Zakresów 2/2 i 3/3")

col_refresh, col_info_bar = st.columns([0.2, 0.8])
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
with st.expander("⚙️ Konfiguracja Algorytmu i Przerwy Nocnej (23:54 ➔ 06:30)", expanded=True):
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
            "Hybryda: Pozycje T+1 + Częstotliwość (zalecana)": "hybrid",
            "Czyste Pozycje T+1 (jak w oryginalnym pliku)": "pure_pos",
            "Częstotliwość liczb (Hot Numbers w oknie W)": "hot",
        }
        strategy_key = strategy_map[strategy_label]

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
            help="Nie sprawdza przejść T+1 ani T+2 przez przerwę nocną między ostatnim losowaniem o 23:54 a porannym o 06:30.",
        )
        strict_session_window = st.checkbox(
            "Resetuj okna W na starcie dnia (06:30)",
            value=True,
            disabled=not respect_night_break,
            help="Każde okno analizy W musi w całości mieścić się w jednej sesji dziennej (06:30–23:54).",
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

# Wybór najlepszego zakresu wg kryterium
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
best_top3 = best_info["next_top3"]
best_details = best_info["next_details"]

# Konsensus z Top 3 najlepszych zakresów
top3_windows = [int(x) for x in df_ranked["Zakres (W)"].head(3).tolist()]
consensus_scores = {}
for rank_i, w_cand in enumerate(top3_windows):
    weight_w = 3 - rank_i  # 3 pkt dla #1, 2 pkt dla #2, 1 pkt dla #3
    cand_nums = detailed_by_window[w_cand]["next_top3"]
    for pos_i, num_val in enumerate(cand_nums):
        weight_pos = 3 - pos_i
        consensus_scores[num_val] = consensus_scores.get(num_val, 0) + weight_w * weight_pos

consensus_sorted = sorted(consensus_scores.items(), key=lambda x: (-x[1], x[0]))
consensus_top2 = [x[0] for x in consensus_sorted[:2]]

# =====================================================================
# SEKCJA GŁÓWNA: 2 NAJBARDZIEJ PRAWDOPODOBNE LICZBY NA KOLEJNE LOSOWANIE
# =====================================================================
st.divider()
st.subheader(f"🔮 Typ Algorytmu na losowanie #{next_draw_id} (godz. {next_time_label})")

pred_col1, pred_col2, pred_col3 = st.columns([1.3, 1.0, 1.2])

with pred_col1:
    st.markdown(
        f"""
        <div style="background: linear-gradient(135deg, #132238 0%, #0d1626 100%);
                    border: 2px solid #00aaff; border-radius: 12px; padding: 18px; text-align: center;">
            <div style="color: #8cc8ff; font-size: 13px; margin-bottom: 8px;">
                NAJLEPSZY ZAKRES: <b>W = {best_w} losowań</b> ({horizon_choice})
            </div>
            <div style="display: flex; justify-content: center; gap: 18px; margin: 12px 0;">
                <div style="width: 68px; height: 68px; border-radius: 50%; background: #00aaff;
                            color: #0b101b; font-size: 28px; font-weight: 800;
                            display: flex; align-items: center; justify-content: center;
                            box-shadow: 0 0 14px rgba(0,170,255,0.65);">
                    {best_top3[0]:02d}
                </div>
                <div style="width: 68px; height: 68px; border-radius: 50%; background: #00aaff;
                            color: #0b101b; font-size: 28px; font-weight: 800;
                            display: flex; align-items: center; justify-content: center;
                            box-shadow: 0 0 14px rgba(0,170,255,0.65);">
                    {best_top3[1]:02d}
                </div>
                <div style="width: 56px; height: 56px; border-radius: 50%; background: #1e2a3d;
                            border: 2px dashed #ffd166; color: #ffd166; font-size: 20px; font-weight: 700;
                            display: flex; align-items: center; justify-content: center; align-self: center;"
                     title="3. liczba uzupełniająca do wariantu 3/3">
                    {best_top3[2]:02d}
                </div>
            </div>
            <div style="color: #cfd8e3; font-size: 12px;">
                <b>2 liczby główne (2/2):</b> {best_top3[0]:02d}, {best_top3[1]:02d} &nbsp;|&nbsp;
                <b>3. liczba do 3/3:</b> {best_top3[2]:02d}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

with pred_col2:
    if use_t2:
        m_22 = best_info["pct_2_2_t2"]
        m_33 = best_info["pct_3_3_t2"]
        b_22 = PROB_2_2_T2
        b_33 = PROB_3_3_T2
        gap_now_22 = best_info["gap_2_2_t2"]["current_gap"]
        gap_avg_22 = best_info["gap_2_2_t2"]["avg_gap"]
        gap_now_33 = best_info["gap_3_3_t2"]["current_gap"]
    else:
        m_22 = best_info["pct_2_2_t1"]
        m_33 = best_info["pct_3_3_t1"]
        b_22 = PROB_2_2_T1
        b_33 = PROB_3_3_T1
        gap_now_22 = best_info["gap_2_2_t1"]["current_gap"]
        gap_avg_22 = best_info["gap_2_2_t1"]["avg_gap"]
        gap_now_33 = best_info["gap_3_3_t1"]["current_gap"]

    st.metric(
        f"Trafialność 2/2 (W={best_w})",
        f"{m_22:.2f}%",
        delta=f"{m_22 - b_22:+.2f} pp vs losowe ({b_22:.2f}%)",
    )
    st.metric(
        f"Trafialność 3/3 (W={best_w})",
        f"{m_33:.2f}%",
        delta=f"{m_33 - b_33:+.2f} pp vs losowe ({b_33:.2f}%)",
    )

with pred_col3:
    avg_txt = f"{gap_avg_22:.1f}" if gap_avg_22 is not None else "-"
    st.metric(
        "Aktualny odstęp od trafienia 2/2",
        f"{gap_now_22} los.",
        delta=f"Średni odstęp: {avg_txt} los. | Akt. 3/3: {gap_now_33}",
        delta_color="off",
    )
    st.markdown(
        f"**Konsensus Top 3 zakresów** (`W = {top3_windows}`):  \n"
        f"Najmocniejsza para wspólna: **`{consensus_top2[0]:02d}`**, **`{consensus_top2[1]:02d}`**"
    )
    reason_lines = []
    for idx_d, d_item in enumerate(best_details):
        tag = "Główna" if idx_d < 2 else "Do 3/3"
        if d_item["pos"] is not None:
            reason_lines.append(
                f"• **{d_item['ball']:02d}** ({tag}): Poz. {d_item['pos']:02d}, "
                f"traf. poz. w W={best_w}: {d_item['pos_hits']}, wystąpienia: {d_item['freq']}"
            )
        else:
            reason_lines.append(
                f"• **{d_item['ball']:02d}** ({tag}): wystąpienia w W={best_w}: {d_item['freq']}"
            )
    st.caption("\n".join(reason_lines))


# =====================================================================
# ZAKŁADKI: 1) RANKING ZAKRESÓW | 2) ODSTĘPY I HISTORIA | 3) TABELA 1500
# =====================================================================
tab_rank, tab_gaps, tab_table1500 = st.tabs([
    "📊 1. Ranking Zakresów (3..25)",
    "⏱️ 2. Statystyki i Odstępy od Trafień",
    "📋 3. Tabela 1500 Losowań (z przerwą 23:54➔06:30)",
])

# ---------------------------------------------------------------------
# ZAKŁADKA 1: PORÓWNANIE WSZYSTKICH ZAKRESÓW 3,4,5,6,7,8,9,10,12,15,20,25
# ---------------------------------------------------------------------
with tab_rank:
    st.subheader("Porównanie skuteczności zakresów (od początku 1500 losowań)")
    st.caption(
        f"Punkt odniesienia (czysty przypadek w Keno 20/70): "
        f"**T+1**: 2/2 = **{PROB_2_2_T1:.2f}%**, 3/3 = **{PROB_3_3_T1:.2f}%** | "
        f"**2 kolejne losowania (T+1 lub T+2)**: 2/2 = **{PROB_2_2_T2:.2f}%**, 3/3 = **{PROB_3_3_T2:.2f}%**."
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
    ]
    st.dataframe(
        df_ranked[display_cols],
        hide_index=True,
        use_container_width=True,
        height=470,
    )

    ch1, ch2 = st.columns(2)
    with ch1:
        st.markdown("**Skuteczność 2/2 (%) dla poszczególnych zakresów**")
        chart_df_22 = df_summary.set_index("Zakres (W)")[["% 2/2 (T+1)", "% 2/2 (T+1/T+2)"]]
        st.bar_chart(chart_df_22)
    with ch2:
        st.markdown("**Skuteczność 3/3 (%) dla poszczególnych zakresów**")
        chart_df_33 = df_summary.set_index("Zakres (W)")[["% 3/3 (T+1)", "% 3/3 (T+1/T+2)"]]
        st.bar_chart(chart_df_33)

# ---------------------------------------------------------------------
# ZAKŁADKA 2: SZCZEGÓŁOWE STATYSTYKI I ODSTĘPY OD TRAFIEŃ
# ---------------------------------------------------------------------
with tab_gaps:
    st.subheader("Szczegółowa analiza odstępów między trafieniami")

    avail_w = df_ranked["Zakres (W)"].tolist()
    inspect_w = st.selectbox(
        "Wybierz zakres do analizy odstępów (domyślnie najlepszy):",
        options=avail_w,
        index=0,
        format_func=lambda x: f"Zakres W = {x} losowań" + (" ⭐ (Najlepszy)" if x == best_w else ""),
    )

    w_data = detailed_by_window[inspect_w]
    g2_t1 = w_data["gap_2_2_t1"]
    g3_t1 = w_data["gap_3_3_t1"]
    g2_t2 = w_data["gap_2_2_t2"]
    g3_t2 = w_data["gap_3_3_t2"]

    def fmt_opt(val):
        return f"{val:.1f}" if isinstance(val, float) else (str(val) if val is not None else "-")

    st.markdown(f"#### Podsumowanie odstępów dla zakresu **W = {inspect_w}**")
    gap_summary_df = pd.DataFrame([
        {
            "Wariant": "2/2 w T+1 (1 losowanie)",
            "Liczba trafień": g2_t1["hits"],
            "Skuteczność (%)": f"{w_data['pct_2_2_t1']:.2f}%",
            "Aktualny odstęp": g2_t1["current_gap"],
            "Średni odstęp": fmt_opt(g2_t1["avg_gap"]),
            "Mediana odstępu": fmt_opt(g2_t1["median_gap"]),
            "Min odstęp": fmt_opt(g2_t1["min_gap"]),
            "Max odstęp (seria bez traf.)": g2_t1["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g2_t1["last_gaps"])) or "-",
        },
        {
            "Wariant": "3/3 w T+1 (1 losowanie)",
            "Liczba trafień": g3_t1["hits"],
            "Skuteczność (%)": f"{w_data['pct_3_3_t1']:.2f}%",
            "Aktualny odstęp": g3_t1["current_gap"],
            "Średni odstęp": fmt_opt(g3_t1["avg_gap"]),
            "Mediana odstępu": fmt_opt(g3_t1["median_gap"]),
            "Min odstęp": fmt_opt(g3_t1["min_gap"]),
            "Max odstęp (seria bez traf.)": g3_t1["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g3_t1["last_gaps"])) or "-",
        },
        {
            "Wariant": "2/2 w T+1 lub T+2 (2 losowania)",
            "Liczba trafień": g2_t2["hits"],
            "Skuteczność (%)": f"{w_data['pct_2_2_t2']:.2f}%",
            "Aktualny odstęp": g2_t2["current_gap"],
            "Średni odstęp": fmt_opt(g2_t2["avg_gap"]),
            "Mediana odstępu": fmt_opt(g2_t2["median_gap"]),
            "Min odstęp": fmt_opt(g2_t2["min_gap"]),
            "Max odstęp (seria bez traf.)": g2_t2["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g2_t2["last_gaps"])) or "-",
        },
        {
            "Wariant": "3/3 w T+1 lub T+2 (2 losowania)",
            "Liczba trafień": g3_t2["hits"],
            "Skuteczność (%)": f"{w_data['pct_3_3_t2']:.2f}%",
            "Aktualny odstęp": g3_t2["current_gap"],
            "Średni odstęp": fmt_opt(g3_t2["avg_gap"]),
            "Mediana odstępu": fmt_opt(g3_t2["median_gap"]),
            "Min odstęp": fmt_opt(g3_t2["min_gap"]),
            "Max odstęp (seria bez traf.)": g3_t2["max_gap"],
            "Ostatnie 10 odstępów": ", ".join(map(str, g3_t2["last_gaps"])) or "-",
        },
    ])
    st.dataframe(gap_summary_df, hide_index=True, use_container_width=True)

    # Historia trafień dla wybranego zakresu
    events = w_data["events_log"]
    if events:
        df_ev = pd.DataFrame(events)
        # Obliczenie odstępu między kolejnymi trafieniami 2/2 (T+1)
        t1_hits_df = df_ev[df_ev["hit_2_2_t1"]].copy()
        if not t1_hits_df.empty:
            t1_hits_df["Odstęp od poprz. 2/2 (T+1)"] = t1_hits_df["trial_idx"].diff().fillna(0).astype(int)
            st.markdown(f"**Wykres ostatnich odstępów między trafieniami 2/2 (T+1) dla W = {inspect_w}**")
            st.line_chart(
                t1_hits_df.tail(50).set_index("target_t1_id")["Odstęp od poprz. 2/2 (T+1)"]
            )

        st.markdown(f"**Dziennik trafień (najnowsze na górze) dla W = {inspect_w}**")
        df_ev_show = df_ev.iloc[::-1].copy()
        df_ev_show = df_ev_show.rename(columns={
            "src_draw_id": "Los. bazowe (T)",
            "src_date": "Data",
            "src_time": "Godz. T",
            "target_t1_id": "Los. T+1",
            "target_t1_time": "Godz. T+1",
            "typ_2": "Typ 2/2",
            "typ_3": "Typ 3/3",
            "hit_2_2_t1": "2/2 (T+1)",
            "hit_3_3_t1": "3/3 (T+1)",
            "hit_2_2_t2": "2/2 (T+1/T+2)",
            "hit_3_3_t2": "3/3 (T+1/T+2)",
        }).drop(columns=["trial_idx"])
        st.dataframe(df_ev_show, hide_index=True, use_container_width=True, height=380)
    else:
        st.info("Brak zarejestrowanych trafień 2/2 ani 3/3 w tym zakresie.")

# ---------------------------------------------------------------------
# ZAKŁADKA 3: TABELA 1500 LOSOWAŃ (Z PRZERWĄ NOCNĄ 23:54 -> 06:30)
# ---------------------------------------------------------------------
with tab_table1500:
    st.subheader(f"📋 Tabela Losowań Keno (załadowano: {len(df)} losowań)")
    st.caption(
        "⬜ **Biały kwadrat**: liczba powtórzona w T+1 (w ramach tej samej sesji dziennej) | "
        "🔴 **Czerwone kółko**: trafienie z T-1 | "
        "🌙 **Fioletowy pasek**: przerwa nocna po 23:54 do 06:30"
    )

    tc1, tc2 = st.columns([1.4, 0.8])
    with tc1:
        view_options = [100, 300, 500, 1000, len(df)]
        view_options = sorted(list(set([v for v in view_options if v <= len(df)])))
        rows_to_show = st.radio(
            "Liczba wierszy widocznych w tabeli HTML:",
            options=view_options,
            index=len(view_options) - 1,  # domyślnie pełne 1500
            horizontal=True,
            format_func=lambda x: f"Wszystkie ({x})" if x == len(df) else f"Ostatnie {x}",
        )
    with tc2:
        # Eksport pełnej tabeli 1500 losowań do CSV
        export_cols = ["draw_id", "draw_date", "draw_time", "session_id", "night_break_before"] + [
            f"pos_{i}" for i in range(1, 21)
        ]
        csv_bytes = df[export_cols].iloc[::-1].to_csv(index=False).encode("utf-8-sig")
        st.download_button(
            label=f"⬇️ Pobierz pełną tabelę CSV ({len(df)} losowań)",
            data=csv_bytes,
            file_name=f"keno_{len(df)}_losowan.csv",
            mime="text/csv",
            use_container_width=True,
        )

    df_view = df.tail(rows_to_show).reset_index(drop=True)
    total_rows = len(df_view)

    headers_cols_html = "".join(
        f"<th class='c-pos'>{col_i}</th>" for col_i in range(1, 21)
    )

    table_rows_html = []
    # Wyświetlamy od najnowszego (góra) do najstarszego (dół)
    for idx in range(total_rows - 1, -1, -1):
        row = df_view.iloc[idx]
        d_id = row["draw_id"]
        d_date = row["draw_date"]
        d_time = row["draw_time"]
        sess_id = row["session_id"]
        nums = row["numbers_list"]

        # Przejście T+1 / T-1 z poszanowaniem przerwy nocnej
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

        # Jeśli przed tym losowaniem (czyli między nim a wierszem niżej w tabeli) była przerwa nocna 23:54 -> 06:30
        if row["night_break_before"] and idx > 0:
            prev_row_time = df_view.iloc[idx - 1]["draw_time"]
            table_rows_html.append(
                f"<tr class='night-row'>"
                f"<td colspan='23'>🌙 PRZERWA NOCNA ({prev_row_time} ➔ {d_time}) — koniec sesji #{sess_id - 1}, start sesji #{sess_id}</td>"
                f"</tr>"
            )

    full_html = f"""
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
    components.html(full_html, height=700, scrolling=False)
