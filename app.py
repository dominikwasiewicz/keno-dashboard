import datetime
import re
from math import comb

import numpy as np
import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components
from bs4 import BeautifulSoup

# =====================================================================
# KONFIGURACJA STRONY (MOBILE-FIRST)
# =====================================================================
st.set_page_config(
    page_title="Keno AI Panel (Mobile)",
    page_icon="🎯",
    layout="centered",
    initial_sidebar_state="collapsed",
)

# Stylizacja przyjazna dla telefonu (duże kule, brak ścisku, responsywne karty)
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.0rem !important;
        padding-bottom: 2.5rem !important;
        padding-left: 0.75rem !important;
        padding-right: 0.75rem !important;
        max-width: 860px !important;
    }
    .keno-card {
        background: linear-gradient(145deg, #161b26, #11151e);
        border: 1px solid #2b3345;
        border-radius: 16px;
        padding: 16px;
        margin-bottom: 14px;
        box-shadow: 0 4px 14px rgba(0, 0, 0, 0.35);
    }
    .keno-balls-wrap {
        display: flex;
        justify-content: center;
        flex-wrap: wrap;
        gap: 14px;
        margin: 14px 0 10px 0;
    }
    .keno-ball {
        width: 62px;
        height: 62px;
        border-radius: 50%;
        background: radial-gradient(circle at 30% 30%, #ffe066, #f59f00 68%, #c97a00);
        color: #111318;
        font-size: 26px;
        font-weight: 800;
        display: flex;
        align-items: center;
        justify-content: center;
        box-shadow: 0 6px 16px rgba(245, 159, 0, 0.35), inset 0 -3px 6px rgba(0,0,0,0.25);
        border: 2px solid #fff3bf;
    }
    .keno-mini-balls {
        display: flex;
        flex-wrap: wrap;
        gap: 5px;
        margin-top: 8px;
    }
    .keno-mini-ball {
        display: inline-flex;
        align-items: center;
        justify-content: center;
        width: 28px;
        height: 28px;
        border-radius: 7px;
        background: #1f2636;
        border: 1px solid #354057;
        color: #dce3f0;
        font-size: 12px;
        font-weight: 700;
    }
    .keno-mini-ball.hit {
        background: rgba(0, 170, 255, 0.25);
        border-color: #00aaff;
        color: #ffffff;
    }
    .badge-pill {
        display: inline-block;
        padding: 4px 10px;
        border-radius: 999px;
        font-size: 12px;
        font-weight: 700;
        margin-right: 6px;
        margin-bottom: 6px;
    }
    .badge-blue { background: rgba(0, 170, 255, 0.18); color: #5cc8ff; border: 1px solid rgba(0, 170, 255, 0.45); }
    .badge-green { background: rgba(46, 204, 113, 0.18); color: #58e394; border: 1px solid rgba(46, 204, 113, 0.45); }
    .badge-amber { background: rgba(255, 193, 7, 0.18); color: #ffd43b; border: 1px solid rgba(255, 193, 7, 0.45); }
    .badge-red { background: rgba(255, 82, 82, 0.18); color: #ff7b7b; border: 1px solid rgba(255, 82, 82, 0.45); }

    /* Responsywna siatka 10x10 dla Mapy 100 losowań */
    .hitmap-grid {
        display: grid;
        grid-template-columns: repeat(10, 1fr);
        gap: 5px;
        margin-top: 10px;
        margin-bottom: 10px;
    }
    .hitmap-cell {
        aspect-ratio: 1 / 1;
        border-radius: 7px;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        font-weight: 800;
        font-size: 13px;
        line-height: 1.05;
        border: 1px solid transparent;
        user-select: none;
    }
    .hitmap-sub {
        font-size: 9px;
        font-weight: 500;
        opacity: 0.78;
    }
    .hm-0 { background: #1a1f2b; color: #6c778f; border-color: #293142; }
    .hm-1 { background: rgba(255, 193, 7, 0.22); color: #ffd43b; border-color: rgba(255, 193, 7, 0.55); }
    .hm-2 { background: rgba(0, 170, 255, 0.30); color: #ffffff; border-color: #00aaff; box-shadow: 0 0 6px rgba(0,170,255,0.35); }
    .hm-3 { background: rgba(46, 204, 113, 0.36); color: #ffffff; border-color: #2ecc71; box-shadow: 0 0 8px rgba(46,204,113,0.45); }

    @media (max-width: 520px) {
        .keno-ball { width: 54px; height: 54px; font-size: 22px; }
        .hitmap-cell { font-size: 11px; border-radius: 5px; }
        .hitmap-sub { font-size: 8px; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# =====================================================================
# 1. POBIERANIE HISTORII LOSOWAŃ (DO 1350, ABY OCENIĆ PEŁNE 1200)
# =====================================================================
@st.cache_data(ttl=90, show_spinner=False)
def fetch_keno_full_history(target_draws: int = 1350):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/124.0.0.0 Safari/537.36"
        )
    }
    session = requests.Session()
    session.headers.update(headers)

    records = []
    seen_ids = set()

    urls = ["https://wynikikeno.pl/"]
    now = datetime.datetime.now()
    # Keno ma ok. 260 losowań dziennie -> 9 dni daje bezpieczny zapas > 1350 losowań
    for days_back in range(0, 10):
        target_date = now - datetime.timedelta(days=days_back)
        formatted_date = target_date.strftime("%d-%m-%Y")
        urls.append(f"https://wynikikeno.pl/losowanie/{formatted_date}")

    for url in urls:
        if len(records) >= target_draws:
            break
        try:
            resp = session.get(url, timeout=8)
            if resp.status_code != 200:
                continue
            resp.encoding = "utf-8"
            soup = BeautifulSoup(resp.text, "html.parser")

            full_text = soup.get_text(" ", strip=True)
            id_matches = list(re.finditer(r"#\s*(\d{6,8})", full_text))

            for idx_m, match in enumerate(id_matches):
                draw_id = match.group(1)
                if draw_id in seen_ids:
                    continue

                prefix_start = max(0, match.start() - 40)
                prefix_text = full_text[prefix_start : match.start()]
                time_matches = re.findall(r"\b(\d{1,2}:\d{2})\b", prefix_text)
                draw_time = time_matches[-1] if time_matches else "--:--"

                block_start = match.end()
                block_end = (
                    id_matches[idx_m + 1].start()
                    if (idx_m + 1 < len(id_matches))
                    else min(len(full_text), block_start + 450)
                )
                block_text = full_text[block_start:block_end]

                mnoznik_m = re.search(r"mnożnik\s*[x×✕\*]?\s*\d+", block_text, re.I)
                if mnoznik_m:
                    balls_text = block_text[mnoznik_m.end() :]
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
                    seen_ids.add(draw_id)
                    keno_sorted = sorted(unique_nums)
                    rec = {
                        "draw_id": draw_id,
                        "draw_time": draw_time,
                        "numbers_list": keno_sorted,
                        "numbers_set": set(keno_sorted),
                    }
                    for i in range(20):
                        rec[f"pos_{i + 1}"] = keno_sorted[i]
                    records.append(rec)

        except Exception:
            continue

    if records:
        df = pd.DataFrame(records)
        df["nr_int"] = pd.to_numeric(df["draw_id"], errors="coerce")
        df = df.sort_values(by="nr_int").drop(columns=["nr_int"]).reset_index(drop=True)
        return df, f"🟢 Załadowano {len(df)} losowań Keno"

    return pd.DataFrame(), "Nie udało się pobrać danych archiwalnych z wynikikeno.pl."


# =====================================================================
# 2. MATEMATYKA TEORETYCZNA (PUNKT ODNIESIENIA)
# =====================================================================
def theoretical_keno_baseline(k_pick: int, max_wait: int = 10) -> dict:
    """Dokładne prawdopodobieństwa hipergeometryczne dla Keno (20 z 70)."""
    def p_exact(m: int) -> float:
        if m < 0 or m > k_pick:
            return 0.0
        return comb(20, m) * comb(50, k_pick - m) / comb(70, k_pick)

    p_doublet = sum(p_exact(m) for m in range(2, k_pick + 1))
    p_triple = sum(p_exact(m) for m in range(3, k_pick + 1)) if k_pick >= 3 else 0.0
    p_at_least_1 = 1.0 - p_exact(0)
    p_doublet_in_10 = 1.0 - (1.0 - p_doublet) ** max_wait
    expected_gap = (1.0 / p_doublet) if p_doublet > 0 else 999.0

    return {
        "p_doublet_pct": p_doublet * 100.0,
        "p_triple_pct": p_triple * 100.0,
        "p_ge1_pct": p_at_least_1 * 100.0,
        "p_doublet_in_10_pct": p_doublet_in_10 * 100.0,
        "expected_gap": expected_gap,
    }


# =====================================================================
# 3. SILNIK STRATEGII I SAMOSPRAWDZANIA (WALK-FORWARD NA 1200 LOSOWAŃ)
# =====================================================================
STRATEGY_DESCRIPTIONS = {
    "Pozycje T+1": (
        "Twój oryginalny system stabilizacji pozycji: wybiera pozycje (1–20), "
        "które najczęściej powtarzały swoje liczby w kolejnym losowaniu T+1."
    ),
    "Gorące (EWMA)": (
        "Wykładnicza średnia ważona częstotliwości — najświeższe losowania w oknie "
        "mają wyższą wagę niż starsze (momentum gorących liczb)."
    ),
    "Opóźnione (Cold Gap)": (
        "System regresji do średniej: szuka liczb o najdłuższej przerwie od ostatniego "
        "wystąpienia i największym deficycie w bieżącym oknie."
    ),
    "Łańcuch Markowa": (
        "Analiza przejść T → T+1: sprawdza, które liczby historycznie najczęściej "
        "wypadały bezpośrednio po zestawie 20 liczb z ostatniego losowania."
    ),
    "Pakiety Par (Ko-wyst.)": (
        "Analiza współwystępowania: wyszukuje pary (i pasującą 3./4. liczbę), "
        "które najczęściej trafiały wspólnie w tym samym losowaniu w badanym oknie."
    ),
    "Hybryda (Zespół)": (
        "Głosowanie ważone łączące 4 komplementarne modele (Pozycje T+1, EWMA, "
        "Łańcuch Markowa i Pakiety Par) — wybiera liczby z najsilniejszym konsensusem."
    ),
}

WINDOWS_TO_TEST = [10, 15, 20, 30, 50, 100]


def _top_k_indices(scores_1d: np.ndarray, k: int) -> np.ndarray:
    """Zwraca k indeksów (0..69) o najwyższych wynikach, deterministycznie."""
    # Dodajemy mikro-tiebreaker, aby sortowanie było stabilne i powtarzalne
    idx = np.argsort(-scores_1d, kind="mergesort")[:k]
    return np.sort(idx)


def _select_cooccurrence_k(cooc_mat: np.ndarray, freq_vec: np.ndarray, k: int) -> np.ndarray:
    """Wybiera najsilniejszą parę z macierzy ko-występowania i dobiera kolejne liczby."""
    # Zerujemy przekątną, by nie wybrać tej samej liczby dwa razy
    mat = cooc_mat.copy()
    np.fill_diagonal(mat, -1)
    # Minimalny bonus za częstotliwość przy remisach
    flat_idx = int(np.argmax(mat))
    a, b = divmod(flat_idx, 70)
    chosen = [a, b]
    while len(chosen) < k:
        # Kolejna liczba maksymalizująca sumę wspólnych trafień z już wybranymi
        affinity = mat[chosen].sum(axis=0).astype(np.float64) + 1e-4 * freq_vec
        for c in chosen:
            affinity[c] = -1e9
        nxt = int(np.argmax(affinity))
        chosen.append(nxt)
    return np.sort(np.array(chosen, dtype=np.int32))


def _prepare_matrices(numbers_lists: list):
    """Buduje macierze NumPy z listy posortowanych losowań (1..70)."""
    n_draws = len(numbers_lists)
    P = np.array(numbers_lists, dtype=np.int32) - 1  # shape (N, 20), wartości 0..69
    B = np.zeros((n_draws, 70), dtype=np.int32)
    rows = np.repeat(np.arange(n_draws), 20)
    B[rows, P.ravel()] = 1

    # Macierz powtórzeń na pozycjach: R_pos[t, p] = 1 jeśli P[t, p] wypadło w t+1
    R_pos = np.zeros((max(n_draws - 1, 0), 20), dtype=np.int32)
    if n_draws > 1:
        next_rows = np.repeat(np.arange(1, n_draws), 20)
        R_pos = B[next_rows, P[:-1].ravel()].reshape(n_draws - 1, 20)

    # Macierz opóźnień (gap): ile losowań minęło od ostatniego trafienia każdej liczby
    gaps = np.zeros((n_draws, 70), dtype=np.int32)
    curr_gap = np.zeros(70, dtype=np.int32)
    for t in range(n_draws):
        curr_gap = np.where(B[t] == 1, 0, curr_gap + 1)
        gaps[t] = curr_gap

    return B, P, R_pos, gaps


def _compute_metrics(hits_arr: np.ndarray, k_pick: int, max_wait: int = 10) -> dict:
    """Oblicza statystyki trafień i serii do 10 losowań."""
    n = len(hits_arr)
    if n == 0:
        return {
            "eval_draws": 0,
            "doublet_count": 0,
            "doublet_pct": 0.0,
            "triple_count": 0,
            "triple_pct": 0.0,
            "ge1_pct": 0.0,
            "win10_pct": 0.0,
            "cycles_le10_pct": 0.0,
            "max_dry_streak": 0,
            "avg_gap": 0.0,
            "current_dry_streak": 0,
            "quality_score": 0.0,
        }

    is_doublet = hits_arr >= 2
    doublet_count = int(is_doublet.sum())
    doublet_pct = doublet_count / n * 100.0
    triple_count = int((hits_arr >= 3).sum()) if k_pick >= 3 else 0
    triple_pct = (triple_count / n * 100.0) if k_pick >= 3 else 0.0
    ge1_pct = float((hits_arr >= 1).mean() * 100.0)

    # Skuteczność w przesuwnym oknie 10 losowań: % okien długości 10 z min. 1 dubletem
    if n >= max_wait:
        cs = np.concatenate(([0], np.cumsum(is_doublet.astype(np.int32))))
        win_sums = cs[max_wait:] - cs[:-max_wait]
        win10_pct = float((win_sums >= 1).mean() * 100.0)
    else:
        win10_pct = 100.0 if doublet_count > 0 else 0.0

    # Odstępy między kolejnymi dubletami i najdłuższa seria bez dubletu
    hit_indices = np.flatnonzero(is_doublet)
    if len(hit_indices) == 0:
        max_dry = n
        current_dry = n
        avg_gap = float(n)
        cycles_le10_pct = 0.0
    else:
        # Odstępy (liczba losowań do kolejnego dubletu)
        first_wait = int(hit_indices[0] + 1)
        between_waits = np.diff(hit_indices).tolist() if len(hit_indices) > 1 else []
        all_waits = [first_wait] + between_waits
        cycles_le10_pct = sum(1 for w in all_waits if w <= max_wait) / len(all_waits) * 100.0
        avg_gap = float(np.mean(all_waits))

        current_dry = int(n - 1 - hit_indices[-1])
        dry_streaks = [int(hit_indices[0])] + [int(g - 1) for g in between_waits] + [current_dry]
        max_dry = int(max(dry_streaks))

    # Złożony Indeks Jakości (preferuje wyższy % dubletów, niezawodność w 10 losowaniach i krótsze serie pudła)
    dry_penalty = max(0.0, (max_dry - max_wait) * 0.35)
    quality_score = (
        doublet_pct * 2.2
        + win10_pct * 0.45
        + cycles_le10_pct * 0.25
        + triple_pct * 1.5
        - dry_penalty
    )

    return {
        "eval_draws": n,
        "doublet_count": doublet_count,
        "doublet_pct": doublet_pct,
        "triple_count": triple_count,
        "triple_pct": triple_pct,
        "ge1_pct": ge1_pct,
        "win10_pct": win10_pct,
        "cycles_le10_pct": cycles_le10_pct,
        "max_dry_streak": max_dry,
        "avg_gap": avg_gap,
        "current_dry_streak": current_dry,
        "quality_score": quality_score,
    }


@st.cache_data(ttl=90, show_spinner=False)
def run_full_backtest(
    numbers_tuple: tuple,
    draw_ids_tuple: tuple,
    draw_times_tuple: tuple,
    k_pick: int = 3,
    target_eval_draws: int = 1200,
    max_wait: int = 10,
):
    """
    Przeprowadza bezwyciekowy backtest (walk-forward) dla 6 systemów x 6 okien
    na ostatnich do 1200 losowaniach oraz wyznacza typy na NASTĘPNE losowanie.
    """
    numbers_lists = [list(x) for x in numbers_tuple]
    n_draws = len(numbers_lists)
    B, P, R_pos, gaps = _prepare_matrices(numbers_lists)

    # Dobieramy dostępne okna tak, by zawsze mieć zapas historii
    available_windows = [w for w in WINDOWS_TO_TEST if w < n_draws - 20]
    if not available_windows:
        available_windows = [max(5, n_draws // 4)]
    max_w = max(available_windows)

    # Zakres ocenianych indeksów t (predykcja z chwili t sprawdzana w t+1)
    # t przebiega od start_t do n_draws - 2 (oceniane), a t = n_draws - 1 to prognoza LIVE
    min_start = max_w + 1
    eval_end_t = n_draws - 2  # ostatnie t, dla którego znamy wynik t+1
    if eval_end_t < min_start:
        min_start = max(1, available_windows[0] + 1)

    eval_start_t = max(min_start, eval_end_t - target_eval_draws + 1)
    eval_ts = np.arange(eval_start_t, eval_end_t + 1)
    n_eval = len(eval_ts)

    # Prekalkulacje skumulowane (O(1) dla każdego okna!)
    cs_B = np.vstack([np.zeros((1, 70), dtype=np.int32), np.cumsum(B, axis=0)])
    cs_R = np.vstack([np.zeros((1, 20), dtype=np.int32), np.cumsum(R_pos, axis=0)])

    # Indeksy do oceny + ostatni indeks (LIVE)
    all_pred_ts = np.append(eval_ts, n_draws - 1)
    n_all_pred = len(all_pred_ts)

    # Przechowywanie wyników
    summary_rows = []
    details_store = {}  # (strategy, window) -> dict(hits, preds_eval, next_pick, metrics)

    # Macierz iloczynu skalarnego B @ B.T potrzebna do Łańcucha Markowa (szybkie BLAS)
    # Dla 1350 losowań to tylko 1350 x 1350 float32 (~7 MB, liczy się w ~10 ms)
    B_f32 = B.astype(np.float32)
    overlap_mat = B_f32 @ B_f32.T  # overlap_mat[t, s] = ile wspólnych kul miały losowania t i s

    for W in available_windows:
        # 1. EWMA dla okna W (liczone raz dla całego szeregu)
        alpha = 2.0 / (W + 1.0)
        ewma_all = np.zeros((n_draws, 70), dtype=np.float64)
        ewma_all[0] = B[0]
        for t in range(1, n_draws):
            ewma_all[t] = alpha * B[t] + (1.0 - alpha) * ewma_all[t - 1]

        # Alokacja predykcji dla 6 systemów: shape (n_all_pred, k_pick), wartości 0..69
        preds = {name: np.zeros((n_all_pred, k_pick), dtype=np.int32) for name in STRATEGY_DESCRIPTIONS}

        # Macierz ko-występowania (aktualizowana przesuwnie w O(1) na krok!)
        # Inicjalizacja na [all_pred_ts[0] - W + 1 .. all_pred_ts[0]]
        t0 = int(all_pred_ts[0])
        init_win = B[t0 - W + 1 : t0 + 1]
        cooc = (init_win.T @ init_win).astype(np.int32)
        prev_t = t0

        for idx_p, t in enumerate(all_pred_ts):
            t = int(t)
            # Aktualizacja okna ko-występowania
            if t > prev_t:
                for step_t in range(prev_t + 1, t + 1):
                    v_add = B[step_t]
                    v_rem = B[step_t - W]
                    cooc += np.outer(v_add, v_add) - np.outer(v_rem, v_rem)
                prev_t = t

            # --- S1: Pozycje T+1 (używa tylko znanych przejść [t-(W-1) .. t-1]) ---
            r_start = max(0, t - (W - 1))
            pos_hits = cs_R[t] - cs_R[r_start]  # suma powtórzeń na każdej z 20 pozycji
            top_pos = np.argsort(-pos_hits, kind="mergesort")[:k_pick]
            s1_balls = np.sort(P[t, top_pos])
            preds["Pozycje T+1"][idx_p] = s1_balls

            # --- S2: Gorące (EWMA) ---
            ewma_scores = ewma_all[t]
            preds["Gorące (EWMA)"][idx_p] = _top_k_indices(ewma_scores, k_pick)

            # --- S3: Opóźnione (Cold Gap + deficyt w oknie W) ---
            win_freq = (cs_B[t + 1] - cs_B[t + 1 - W]).astype(np.float64)
            expected_f = W * (20.0 / 70.0)
            deficit = np.maximum(0.0, expected_f - win_freq)
            gap_norm = gaps[t].astype(np.float64) / (np.max(gaps[t]) + 1e-6)
            def_norm = deficit / (np.max(deficit) + 1e-6)
            cold_scores = gap_norm * 0.65 + def_norm * 0.35
            preds["Opóźnione (Cold Gap)"][idx_p] = _top_k_indices(cold_scores, k_pick)

            # --- S4: Łańcuch Markowa (przejścia s -> s+1 dla s w [t-W .. t-1]) ---
            m_start = max(0, t - W)
            # Wagi z nakładania się losowania s z bieżącym losowaniem t
            w_overlap = overlap_mat[t, m_start:t]  # shape (len,)
            # Wynik kandydata y = suma w_overlap[s] * B[s+1, y]
            markov_scores = w_overlap @ B_f32[m_start + 1 : t + 1]
            preds["Łańcuch Markowa"][idx_p] = _top_k_indices(markov_scores, k_pick)

            # --- S5: Pakiety Par (Ko-występowanie) ---
            preds["Pakiety Par (Ko-wyst.)"][idx_p] = _select_cooccurrence_k(cooc, win_freq, k_pick)

            # --- S6: Hybryda (Zespół — głosowanie ważone znormalizowanych rankingów) ---
            # Pozycje T+1 mapowane na 70 liczb
            pos_70 = np.zeros(70, dtype=np.float64)
            pos_70[P[t]] = pos_hits.astype(np.float64)
            pos_70 /= (pos_70.max() + 1e-6)

            ewma_n = ewma_scores / (ewma_scores.max() + 1e-6)
            markov_n = markov_scores.astype(np.float64) / (float(markov_scores.max()) + 1e-6)

            cooc_no_diag = cooc.copy()
            np.fill_diagonal(cooc_no_diag, 0)
            cooc_deg = cooc_no_diag.max(axis=1).astype(np.float64)
            cooc_n = cooc_deg / (cooc_deg.max() + 1e-6)

            ensemble_scores = 0.30 * pos_70 + 0.25 * ewma_n + 0.25 * markov_n + 0.20 * cooc_n
            preds["Hybryda (Zespół)"][idx_p] = _top_k_indices(ensemble_scores, k_pick)

        # Wektoryzowana ocena trafień dla wszystkich 6 systemów na oknie W
        target_B = B[eval_ts + 1]  # rzeczywiste wyniki w losowaniu T+1
        row_idx_eval = np.repeat(np.arange(n_eval), k_pick)

        for strat_name in STRATEGY_DESCRIPTIONS:
            pred_eval = preds[strat_name][:-1]  # shape (n_eval, k_pick)
            next_pick = (preds[strat_name][-1] + 1).tolist()  # liczby 1..70 na kolejne losowanie

            hit_flags = target_B[row_idx_eval, pred_eval.ravel()].reshape(n_eval, k_pick)
            hits_per_draw = hit_flags.sum(axis=1)

            metrics = _compute_metrics(hits_per_draw, k_pick=k_pick, max_wait=max_wait)
            summary_rows.append(
                {
                    "System": strat_name,
                    "Zakres (W)": W,
                    "Ocenione los.": metrics["eval_draws"],
                    "Dublety (≥2)": metrics["doublet_count"],
                    "Trafność dubletu %": round(metrics["doublet_pct"], 2),
                    "Trójki (3/3)": metrics["triple_count"],
                    "Trafność 3/3 %": round(metrics["triple_pct"], 2),
                    "Skut. w 10 los. %": round(metrics["win10_pct"], 1),
                    "Serie ≤10 los. %": round(metrics["cycles_le10_pct"], 1),
                    "Maks. przerwa": metrics["max_dry_streak"],
                    "Śr. odstęp": round(metrics["avg_gap"], 1),
                    "Akt. przerwa": metrics["current_dry_streak"],
                    "Indeks Jakości": round(metrics["quality_score"], 2),
                }
            )
            details_store[(strat_name, W)] = {
                "hits": hits_per_draw,
                "preds_eval": pred_eval + 1,  # 1..70
                "next_pick": next_pick,
                "metrics": metrics,
            }

    df_summary = (
        pd.DataFrame(summary_rows)
        .sort_values(by=["Indeks Jakości", "Trafność dubletu %", "Skut. w 10 los. %"], ascending=False)
        .reset_index(drop=True)
    )

    # Meta-dane ocenianych losowań docelowych (T+1)
    eval_target_indices = eval_ts + 1
    eval_meta = {
        "target_ids": [draw_ids_tuple[i] for i in eval_target_indices],
        "target_times": [draw_times_tuple[i] for i in eval_target_indices],
        "target_sets": [set(numbers_lists[i]) for i in eval_target_indices],
    }

    return df_summary, details_store, eval_meta, n_eval


# =====================================================================
# 4. INTERFEJS APLIKACJI (MOBILE-FRIENDLY)
# =====================================================================
col_head_l, col_head_r = st.columns([3.2, 1.2])
with col_head_l:
    st.markdown("### 🎯 Keno Panel AI (Mobile)")
with col_head_r:
    if st.button("🔄 Odśwież", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

with st.spinner("Pobieram historię do 1350 losowań z wynikikeno.pl..."):
    df, status_msg = fetch_keno_full_history(target_draws=1350)

if df.empty or len(df) < 30:
    st.error(status_msg)
    st.stop()

last_draw = df.iloc[-1]
st.caption(f"{status_msg} • Ostatnie: **#{last_draw['draw_id']}** ({last_draw['draw_time']})")

# Kompaktowy pasek ustawień na górze (wygodny kciukiem na telefonie)
with st.container():
    c_set1, c_set2 = st.columns([1.3, 1.0])
    with c_set1:
        k_pick = st.radio(
            "Ile liczb typuje algorytm?",
            options=[2, 3, 4],
            index=1,  # domyślnie 3 liczby (cel: dublet w <=10 los. lub trójka)
            horizontal=True,
            format_func=lambda x: f"{x} liczby" if x in (2, 3, 4) else f"{x} liczb",
        )
    with c_set2:
        eval_depth = st.selectbox(
            "Głębokość autotestu",
            options=[1200, 800, 500, 300],
            index=0,
            format_func=lambda x: f"Ostatnie {x} losowań",
        )

# Uruchamiamy silnik samosprawdzania
numbers_tuple = tuple(tuple(x) for x in df["numbers_list"].tolist())
draw_ids_tuple = tuple(df["draw_id"].tolist())
draw_times_tuple = tuple(df["draw_time"].tolist())

with st.spinner("Algorytm testuje 6 systemów i dobiera najlepszy zakres na 1200 losowaniach..."):
    df_rank, details_store, eval_meta, actual_eval_n = run_full_backtest(
        numbers_tuple=numbers_tuple,
        draw_ids_tuple=draw_ids_tuple,
        draw_times_tuple=draw_times_tuple,
        k_pick=k_pick,
        target_eval_draws=eval_depth,
        max_wait=10,
    )

baseline = theoretical_keno_baseline(k_pick=k_pick, max_wait=10)

# Domyślnie wybieramy zwycięzcę rankingu (Nr 1)
best_row = df_rank.iloc[0]
best_sys = str(best_row["System"])
best_win = int(best_row["Zakres (W)"])

# Pozwalamy użytkownikowi zostać przy Auto (#1) albo podejrzeć dowolną inną strategię
mode_options = ["🤖 Auto (Najlepszy z testu)"] + [
    f"{r['System']} • okno {int(r['Zakres (W)'])} ({r['Trafność dubletu %']}%)"
    for _, r in df_rank.iterrows()
]
selected_mode = st.selectbox("Aktywny algorytm:", options=mode_options, index=0)

if selected_mode.startswith("🤖 Auto"):
    active_sys, active_win = best_sys, best_win
else:
    idx_choice = mode_options.index(selected_mode) - 1
    active_sys = str(df_rank.iloc[idx_choice]["System"])
    active_win = int(df_rank.iloc[idx_choice]["Zakres (W)"])

active_data = details_store[(active_sys, active_win)]
active_metrics = active_data["metrics"]
next_pick = active_data["next_pick"]

# Zakładki mobilne
tab_live, tab_map100, tab_rank, tab_classic = st.tabs(
    ["🎯 Typ LIVE", "🗺️ Mapa 100", "🤖 Ranking 1200", "📋 Tabela T+1"]
)

# =====================================================================
# ZAKŁADKA 1: TYP NA NASTĘPNE LOSOWANIE (GŁÓWNY EKRAN TELEFONU)
# =====================================================================
with tab_live:
    balls_html = "".join(f"<div class='keno-ball'>{n:02d}</div>" for n in next_pick)
    streak_now = active_metrics["current_dry_streak"]
    streak_badge_cls = "badge-green" if streak_now <= 5 else ("badge-amber" if streak_now <= 9 else "badge-red")
    streak_label = (
        f"Przerwa od dubletu: {streak_now} los."
        if streak_now > 0
        else "Ostatnie losowanie: TRAFIONY DUBLET!"
    )

    st.markdown(
        f"""
        <div class="keno-card">
            <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:6px;">
                <span style="color:#9fb0cc; font-size:13px; font-weight:600;">
                    TYP NA KOLEJNE LOSOWANIE (po #{last_draw['draw_id']})
                </span>
                <span class="badge-pill {streak_badge_cls}">{streak_label}</span>
            </div>
            <div class="keno-balls-wrap">{balls_html}</div>
            <div style="text-align:center; margin-top:8px;">
                <span class="badge-pill badge-blue">System: {active_sys}</span>
                <span class="badge-pill badge-green">Najlepszy zakres: {active_win} losowań</span>
            </div>
            <div style="color:#95a2b8; font-size:12px; text-align:center; margin-top:6px;">
                {STRATEGY_DESCRIPTIONS[active_sys]}
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Kluczowe statystyki z autotestu (czytelna siatka 2x2 na telefon)
    m1, m2 = st.columns(2)
    diff_dbl = active_metrics["doublet_pct"] - baseline["p_doublet_pct"]
    m1.metric(
        f"Trafność dubletu ({actual_eval_n} los.)",
        f"{active_metrics['doublet_pct']:.1f}%",
        f"{diff_dbl:+.1f} pp vs losowość ({baseline['p_doublet_pct']:.1f}%)",
    )
    diff_w10 = active_metrics["win10_pct"] - baseline["p_doublet_in_10_pct"]
    m2.metric(
        "Dublet w oknie ≤10 los.",
        f"{active_metrics['win10_pct']:.1f}%",
        f"{diff_w10:+.1f} pp vs baza ({baseline['p_doublet_in_10_pct']:.1f}%)",
    )

    m3, m4 = st.columns(2)
    m3.metric(
        "Śr. odstęp / Maks. przerwa",
        f"{active_metrics['avg_gap']:.1f} / {active_metrics['max_dry_streak']} los.",
        f"Serie ≤10 los.: {active_metrics['cycles_le10_pct']:.0f}%",
    )
    if k_pick >= 3:
        m4.metric(
            "Trafione trójki (3/3)",
            f"{active_metrics['triple_count']} ({active_metrics['triple_pct']:.2f}%)",
            f"Teoria: {baseline['p_triple_pct']:.2f}%",
        )
    else:
        m4.metric(
            "Min. 1 trafna liczba",
            f"{active_metrics['ge1_pct']:.1f}%",
            f"Teoria: {baseline['p_ge1_pct']:.1f}%",
        )

    # Podgląd ostatniego losowania (czytelne kafelki zamiast szerokiej tabeli)
    last_set = last_draw["numbers_set"]
    # Pokaż też, jak poszedł typ na ostatnie zweryfikowane losowanie
    last_eval_pred = active_data["preds_eval"][-1].tolist()
    last_eval_hits = int(active_data["hits"][-1])
    mini_balls = "".join(
        f"<span class='keno-mini-ball {'hit' if n in last_eval_pred else ''}'>{n:02d}</span>"
        for n in last_draw["numbers_list"]
    )
    st.markdown(
        f"""
        <div class="keno-card">
            <div style="font-size:13px; color:#c8d3e6; font-weight:700;">
                Ostatnie losowanie #{last_draw['draw_id']} ({last_draw['draw_time']})
            </div>
            <div style="font-size:12px; color:#8fa0bd; margin-top:2px;">
                Typ algorytmu na to losowanie: <b>{', '.join(f'{x:02d}' for x in last_eval_pred)}</b>
                ➔ Trafiono: <b>{last_eval_hits}/{k_pick}</b>
            </div>
            <div class="keno-mini-balls">{mini_balls}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.expander("ℹ️ Ważna informacja o prawdopodobieństwie w Keno"):
        st.markdown(
            f"""
            Losowania Keno (20 liczb z 70) są niezależne, więc żaden algorytm nie zagwarantuje 40–100% trafień w **pojedynczym** losowaniu.
            Dla wybranego trybu **{k_pick} liczb** matematyczna baza losowa wynosi:
            - **Dublet (≥2 trafienia) w 1 losowaniu:** `{baseline['p_doublet_pct']:.2f}%`
            - **Przynajmniej 1 dublet w ciągu 10 losowań:** `{baseline['p_doublet_in_10_pct']:.2f}%`
            - **Średni teoretyczny odstęp między dubletami:** co `{baseline['expected_gap']:.1f}` losowań

            Algorytm powyżej sprawdza wszystkie strategie **bez podglądania przyszłości** (walk-forward) na ostatnich `{actual_eval_n}` losowaniach i wybiera konfigurację o najlepszym bilansie skuteczności i długości przerw.
            """
        )


# =====================================================================
# ZAKŁADKA 2: MAPA TRAFIEŃ Z OSTATNICH 100 LOSOWAŃ + STATYSTYKI
# =====================================================================
with tab_map100:
    st.markdown(f"#### 🗺️ Mapa trafień — ostatnie 100 losowań")
    st.caption(
        f"Aktywny model: **{active_sys}** (okno **{active_win}**) • Liczby na kuponie: **{k_pick}**"
    )

    map_n = min(100, len(active_data["hits"]))
    hits_100 = active_data["hits"][-map_n:]
    preds_100 = active_data["preds_eval"][-map_n:]
    ids_100 = eval_meta["target_ids"][-map_n:]
    times_100 = eval_meta["target_times"][-map_n:]
    sets_100 = eval_meta["target_sets"][-map_n:]

    metrics_100 = _compute_metrics(hits_100, k_pick=k_pick, max_wait=10)

    # Statystyki 100 losowań (2x2)
    s1, s2 = st.columns(2)
    s1.metric("Dublety w 100 los.", f"{metrics_100['doublet_count']} ({metrics_100['doublet_pct']:.0f}%)")
    s2.metric("Skuteczność w oknie ≤10", f"{metrics_100['win10_pct']:.1f}%")

    s3, s4 = st.columns(2)
    s3.metric("Maks. przerwa (100 los.)", f"{metrics_100['max_dry_streak']} los.")
    if k_pick >= 3:
        s4.metric("Trójki (3/3) w 100 los.", f"{metrics_100['triple_count']}")
    else:
        s4.metric("Trafienia 1/2 w 100 los.", f"{int((hits_100 == 1).sum())}")

    # Legenda
    st.markdown(
        """
        <div style="display:flex; flex-wrap:wrap; gap:8px; font-size:12px; margin:6px 0 4px 0;">
            <span class="badge-pill badge-green">🟩 3+ trafień</span>
            <span class="badge-pill badge-blue">🟦 2 (Dublet)</span>
            <span class="badge-pill badge-amber">🟨 1 trafienie</span>
            <span class="badge-pill" style="background:#1a1f2b; color:#8b95aa; border:1px solid #2e374a;">⬛ 0 (Pudło)</span>
        </div>
        <div style="font-size:11px; color:#8b95aa;">
            Kolejność kafelków: od najnowszego (lewy górny róg, <b>#1</b>) do najstarszego (<b>#100</b>). Najedź/stuknij kafelek, aby zobaczyć szczegóły.
        </div>
        """,
        unsafe_allow_html=True,
    )

    # Siatka 10x10 (od najnowszego do najstarszego)
    cells_html = []
    for rev_i in range(map_n - 1, -1, -1):
        order_nr = map_n - rev_i  # 1 = najnowsze
        h = int(hits_100[rev_i])
        d_id = ids_100[rev_i]
        d_tm = times_100[rev_i]
        p_nums = ", ".join(f"{x:02d}" for x in preds_100[rev_i])
        matched = sorted([int(x) for x in preds_100[rev_i] if int(x) in sets_100[rev_i]])
        matched_str = ", ".join(f"{x:02d}" for x in matched) if matched else "brak"

        cls = "hm-3" if h >= 3 else (f"hm-{h}")
        tooltip = f"Los. #{d_id} ({d_tm}) | Typ: [{p_nums}] | Trafione: {h} ({matched_str})"
        cells_html.append(
            f"<div class='hitmap-cell {cls}' title='{tooltip}'>"
            f"<span>{h}</span><span class='hitmap-sub'>-{order_nr}</span></div>"
        )

    st.markdown(f"<div class='hitmap-grid'>{''.join(cells_html)}</div>", unsafe_allow_html=True)

    # Rozkład przerw między dubletami w ostatnich 100 losowaniach
    st.markdown("##### 📋 Historia ostatnich 100 losowań (szczegóły)")
    hist_rows = []
    for rev_i in range(map_n - 1, -1, -1):
        h = int(hits_100[rev_i])
        pred_list = [int(x) for x in preds_100[rev_i]]
        matched = [x for x in pred_list if x in sets_100[rev_i]]
        status_icon = "🟩 3+" if h >= 3 else ("🟦 Dublet" if h == 2 else ("🟨 1" if h == 1 else "⬛ 0"))
        hist_rows.append(
            {
                "Losowanie": f"#{ids_100[rev_i]}",
                "Czas": times_100[rev_i],
                "Typ": " ".join(f"{x:02d}" for x in pred_list),
                "Trafione": " ".join(f"{x:02d}" for x in matched) if matched else "—",
                "Wynik": status_icon,
            }
        )
    st.dataframe(
        pd.DataFrame(hist_rows),
        hide_index=True,
        use_container_width=True,
        height=380,
    )


# =====================================================================
# ZAKŁADKA 3: RANKING 6 SYSTEMÓW I ZAKRESÓW (AUTOTEST 1200 LOSOWAŃ)
# =====================================================================
with tab_rank:
    st.markdown(f"#### 🤖 Autotest: 6 systemów × {len(WINDOWS_TO_TEST)} zakresów ({actual_eval_n} los.)")
    st.caption(
        f"Baza losowa dla {k_pick} liczb: dublet **{baseline['p_doublet_pct']:.2f}%** | "
        f"dublet w 10 los.: **{baseline['p_doublet_in_10_pct']:.1f}%**"
    )

    # Podsumowanie najlepszego zakresu dla każdego systemu
    st.markdown("##### 🏆 Najlepszy zakres (W) dla każdego systemu")
    best_per_sys = (
        df_rank.sort_values(by="Indeks Jakości", ascending=False)
        .groupby("System", as_index=False)
        .first()
        .sort_values(by="Indeks Jakości", ascending=False)
    )
    compact_cols = [
        "System",
        "Zakres (W)",
        "Trafność dubletu %",
        "Skut. w 10 los. %",
        "Maks. przerwa",
        "Indeks Jakości",
    ]
    st.dataframe(
        best_per_sys[compact_cols],
        hide_index=True,
        use_container_width=True,
    )

    # Wykres porównawczy skuteczności w oknie 10 losowań
    st.markdown("##### 📊 Porównanie skuteczności w oknie 10 losowań (%)")
    chart_df = best_per_sys.set_index("System")[["Skut. w 10 los. %", "Trafność dubletu %"]]
    st.bar_chart(chart_df, height=260)

    # Pełna tabela 36 kombinacji
    with st.expander("📂 Pełny ranking wszystkich kombinacji (System × Zakres)"):
        st.dataframe(
            df_rank,
            hide_index=True,
            use_container_width=True,
            height=420,
        )


# =====================================================================
# ZAKŁADKA 4: KLASYCZNA TABELA POZYCJI T+1 (WERSJA KOMPAKTOWA)
# =====================================================================
with tab_classic:
    st.markdown("#### 📋 Klasyczna analiza pozycji T+1 (z Twojego pliku)")
    classic_win = st.radio(
        "Zakres analizy pozycji:",
        options=[15, 20, 30, 50, 100],
        index=1,
        horizontal=True,
    )
    df_win = df.tail(min(classic_win, len(df))).copy().reset_index(drop=True)
    sets_list = df_win["numbers_set"].tolist()
    total_trans = len(df_win) - 1

    pos_rows = []
    for i in range(1, 21):
        col_name = f"pos_{i}"
        vals = df_win[col_name].tolist()
        rep_cnt = sum(1 for k in range(total_trans) if vals[k] in sets_list[k + 1])
        rep_pct = (rep_cnt / total_trans * 100.0) if total_trans > 0 else 0.0
        pos_rows.append(
            {
                "Pozycja": f"Poz. {i:02d}",
                "Trafienia T+1": rep_cnt,
                "Skuteczność %": round(rep_pct, 1),
                "Liczba teraz": int(last_draw[col_name]),
                "Średnia": round(float(df_win[col_name].mean()), 1),
            }
        )
    df_pos_classic = (
        pd.DataFrame(pos_rows)
        .sort_values(by="Trafienia T+1", ascending=False, kind="mergesort")
        .reset_index(drop=True)
    )
    st.dataframe(
        df_pos_classic,
        hide_index=True,
        use_container_width=True,
        height=440,
    )

    with st.expander("🔍 Podgląd ostatnich 15 losowań (kolorowane powtórzenia)"):
        df_sub = df.tail(15).copy().reset_index(drop=True)
        rows_html = []
        for idx in range(len(df_sub) - 1, -1, -1):
            r = df_sub.iloc[idx]
            nxt = df_sub.iloc[idx + 1]["numbers_set"] if idx + 1 < len(df_sub) else set()
            prv = df_sub.iloc[idx - 1]["numbers_set"] if idx - 1 >= 0 else set()
            cells = []
            for n in r["numbers_list"]:
                is_src = n in nxt
                is_hit = n in prv
                if is_src and is_hit:
                    style = "border:2px solid #fff; background:rgba(255,51,51,0.35); color:#fff; border-radius:50%;"
                elif is_src:
                    style = "border:1.5px solid #fff; color:#fff; border-radius:4px;"
                elif is_hit:
                    style = "border:1.5px solid #ff4d4d; background:rgba(255,51,51,0.22); color:#ff7878; border-radius:50%;"
                else:
                    style = "color:#8d97ab;"
                cells.append(
                    f"<td style='padding:3px 2px; text-align:center;'>"
                    f"<span style='display:inline-flex; align-items:center; justify-content:center; "
                    f"width:22px; height:22px; font-size:10px; font-weight:700; {style}'>{n:02d}</span></td>"
                )
            rows_html.append(
                f"<tr style='border-bottom:1px solid #242a38;'>"
                f"<td style='padding:4px 5px; font-size:10px; color:#fff; font-weight:700; white-space:nowrap;'>#{r['draw_id']}</td>"
                f"{''.join(cells)}</tr>"
            )
        html_tbl = f"""
        <div style='overflow-x:auto; background:#0e1117; border:1px solid #2b3345; border-radius:10px; padding:4px; font-family:sans-serif;'>
            <table style='width:100%; border-collapse:collapse;'>
                <tbody>{''.join(rows_html)}</tbody>
            </table>
        </div>
        """
        components.html(html_tbl, height=430, scrolling=True)
