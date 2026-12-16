import datetime
import re
from itertools import combinations
from math import comb

import numpy as np
import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components
from bs4 import BeautifulSoup

# =====================================================================
# KONFIGURACJA STRONY (MOBILE-FIRST, BEZ WYSUWANIA KLAWIATURY)
# =====================================================================
st.set_page_config(
    page_title="Keno AI Panel v3 (Pary 2415)",
    page_icon="🎯",
    layout="centered",
    initial_sidebar_state="collapsed",
)

st.markdown(
    """
    <style>
    .block-container {
        padding-top: 0.9rem !important;
        padding-bottom: 2.5rem !important;
        padding-left: 0.75rem !important;
        padding-right: 0.75rem !important;
        max-width: 860px !important;
    }
    .keno-card {
        background: linear-gradient(145deg, #161d2b, #0f141f);
        border: 1px solid #2d384f;
        border-radius: 16px;
        padding: 15px;
        margin-bottom: 12px;
        box-shadow: 0 4px 14px rgba(15, 23, 42, 0.22);
        color: #f1f5f9;
    }
    .signal-bar {
        border-radius: 12px;
        padding: 10px 14px;
        margin-bottom: 12px;
        font-weight: 800;
        font-size: 13.5px;
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
    }
    .signal-go {
        background: linear-gradient(90deg, #14532d, #166534);
        border: 1.5px solid #22c55e;
        color: #f0fdf4;
    }
    .signal-wait {
        background: linear-gradient(90deg, #422006, #713f12);
        border: 1.5px solid #eab308;
        color: #fefce8;
    }
    .pairs-live-wrap {
        display: flex;
        flex-wrap: wrap;
        justify-content: center;
        gap: 10px;
        margin: 14px 0 8px 0;
    }
    .pair-live-card {
        background: #1a2336;
        border: 1.5px solid #f59f00;
        border-radius: 14px;
        padding: 8px 12px;
        display: flex;
        flex-direction: column;
        align-items: center;
        gap: 5px;
        min-width: 104px;
        box-shadow: 0 4px 12px rgba(245, 159, 0, 0.20);
    }
    .pair-live-label {
        font-size: 10.5px;
        font-weight: 700;
        color: #93c5fd;
        letter-spacing: 0.4px;
    }
    .pair-live-balls {
        display: flex;
        align-items: center;
        gap: 7px;
    }
    .keno-ball {
        width: 46px;
        height: 46px;
        border-radius: 50%;
        background: radial-gradient(circle at 30% 30%, #ffe066, #f59f00 68%, #c97a00);
        color: #111827;
        font-size: 20px;
        font-weight: 900;
        display: flex;
        align-items: center;
        justify-content: center;
        box-shadow: 0 4px 10px rgba(245, 159, 0, 0.35), inset 0 -2px 5px rgba(0,0,0,0.25);
        border: 2px solid #fff3bf;
    }
    .keno-ball.big {
        width: 60px;
        height: 60px;
        font-size: 25px;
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
        background: #1e293b;
        border: 1px solid #334155;
        color: #e2e8f0;
        font-size: 12px;
        font-weight: 700;
    }
    .keno-mini-ball.hit {
        background: #0284c7;
        border-color: #38bdf8;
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
        line-height: 1.2;
    }
    .badge-green  { background: #16a34a; color: #ffffff; border: 1px solid #15803d; }
    .badge-blue   { background: #0284c7; color: #ffffff; border: 1px solid #0369a1; }
    .badge-purple { background: #7c3aed; color: #ffffff; border: 1px solid #6d28d9; }
    .badge-amber  { background: #fef08a; color: #713f12; border: 1px solid #ca8a04; }
    .badge-gray   { background: #e2e8f0; color: #334155; border: 1px solid #94a3b8; }
    .badge-red    { background: #dc2626; color: #ffffff; border: 1px solid #b91c1c; }

    /* Sekcje dni i siatka 10 kolumn dla Mapy 100 */
    .session-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        flex-wrap: wrap;
        gap: 6px;
        max-width: 560px;
        margin: 10px auto 4px auto;
        padding: 6px 10px;
        border-radius: 8px;
        background: #f1f5f9;
        border: 1px solid #cbd5e1;
        color: #0f172a;
        font-size: 12px;
        font-weight: 700;
    }
    .night-divider {
        max-width: 560px;
        margin: 12px auto 6px auto;
        padding: 6px 12px;
        border-radius: 8px;
        background: #1e1b4b;
        border: 1px solid #4338ca;
        color: #e0e7ff;
        font-size: 12px;
        font-weight: 700;
        text-align: center;
    }
    .gap-divider {
        max-width: 560px;
        margin: 12px auto 6px auto;
        padding: 6px 12px;
        border-radius: 8px;
        background: #7c2d12;
        border: 1px solid #ea580c;
        color: #ffedd5;
        font-size: 12px;
        font-weight: 700;
        text-align: center;
    }
    .hitmap-grid {
        display: grid;
        grid-template-columns: repeat(10, 1fr);
        gap: 5px;
        max-width: 560px;
        margin: 6px auto 10px auto;
    }
    .hitmap-cell {
        position: relative;
        aspect-ratio: 1 / 1;
        border-radius: 8px;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        font-weight: 800;
        line-height: 1.05;
        border: 1.5px solid transparent;
        user-select: none;
        box-sizing: border-box;
    }
    .hitmap-cell.sig-dot::after {
        content: "";
        position: absolute;
        top: 3px;
        right: 3px;
        width: 6px;
        height: 6px;
        border-radius: 50%;
        background: #22c55e;
        box-shadow: 0 0 4px rgba(0,0,0,0.45);
    }
    .hitmap-cell.dimmed {
        opacity: 0.22;
    }
    .hm-val { font-size: 17px; font-weight: 900; }
    .hm-sub { font-size: 9.5px; font-weight: 700; margin-top: 2px; opacity: 0.88; }
    .hm-idx { display: none; }
    .hm-time { display: inline; }

    .hm-0 { background: #e2e8f0; color: #475569; border-color: #cbd5e1; }
    .hm-1 { background: #fef08a; color: #713f12; border-color: #eab308; }
    .hm-2 { background: #0284c7; color: #ffffff; border-color: #0369a1; box-shadow: 0 2px 6px rgba(2, 132, 199, 0.35); }
    .hm-3 { background: #16a34a; color: #ffffff; border-color: #15803d; box-shadow: 0 2px 7px rgba(22, 163, 74, 0.40); }

    @media (max-width: 520px) {
        .keno-ball { width: 42px; height: 42px; font-size: 18px; }
        .keno-ball.big { width: 54px; height: 54px; font-size: 22px; }
        .hitmap-grid { gap: 4px; }
        .hitmap-cell { border-radius: 6px; }
        .hm-val { font-size: 14px; }
        .hm-sub { font-size: 8.5px; margin-top: 1px; }
        .hm-time { display: none; }
        .hm-idx { display: inline; }
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# =====================================================================
# 1. POBIERANIE HISTORII LOSOWAŃ (DO 1500, ABY OCENIĆ 1200 DZIENNYCH)
# =====================================================================
@st.cache_data(ttl=90, show_spinner=False)
def fetch_keno_full_history(target_draws: int = 1500):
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
# 2. WYKRYWANIE PRZERW NOCNYCH (23:54–06:34) I LUK W DRAW_ID
# =====================================================================
def _parse_hhmm(time_str: str):
    if not isinstance(time_str, str):
        return None
    m = re.match(r"^(\d{1,2}):(\d{2})$", time_str.strip())
    if not m:
        return None
    hh, mm = int(m.group(1)), int(m.group(2))
    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return hh * 60 + mm
    return None


def analyze_sessions(draw_ids: tuple, draw_times: tuple):
    n = len(draw_ids)
    valid_trans = np.ones(max(n - 1, 0), dtype=bool)
    break_reasons = [""] * max(n - 1, 0)
    session_ids = np.zeros(n, dtype=np.int32)

    curr_session = 0
    for t in range(n - 1):
        try:
            id_diff = int(draw_ids[t + 1]) - int(draw_ids[t])
        except ValueError:
            id_diff = 1

        m_curr = _parse_hhmm(draw_times[t])
        m_next = _parse_hhmm(draw_times[t + 1])

        is_night = False
        is_gap = id_diff != 1

        if m_curr is not None and m_next is not None:
            dt = m_next - m_curr
            if dt < 0:
                is_night = True
            elif dt > 45:
                is_gap = True

        if is_night:
            valid_trans[t] = False
            break_reasons[t] = "night"
            curr_session += 1
        elif is_gap:
            valid_trans[t] = False
            break_reasons[t] = "gap"
            curr_session += 1

        session_ids[t + 1] = curr_session

    return valid_trans, break_reasons, session_ids


# =====================================================================
# 3. TRYBY KUPONÓW DUBLETÓW I DOKŁADNA MATEMATYKA TEORETYCZNA
# =====================================================================
COUPON_MODES = {
    "1 para": {
        "n_pairs": 1,
        "kind": "disjoint",
        "label": "1 para (2 liczby)",
        "desc": "1 kupon 2/2 na losowanie.",
    },
    "3 pary (rozł.)": {
        "n_pairs": 3,
        "kind": "disjoint",
        "label": "3 pary rozłączne (6 liczb)",
        "desc": "3 kupony 2/2 bez wspólnych liczb — wyższa szansa na dublet niż system 3 liczb przy tym samym koszcie 3 kuponów.",
    },
    "3 liczby (3 pary)": {
        "n_pairs": 3,
        "kind": "wheel3",
        "label": "3 liczby ➔ 3 pary (A-B, A-C, B-C)",
        "desc": "3 kupony 2/2 z 3 liczb (lub 1 kupon na 3 liczby); trafienie 3/3 wygrywa wszystkie 3 dublety naraz.",
    },
    "5 par (rozł.)": {
        "n_pairs": 5,
        "kind": "disjoint",
        "label": "5 par rozłącznych (10 liczb)",
        "desc": "5 kuponów 2/2 bez wspólnych liczb — najszybsze wpadanie dubletów (okno ≤10 losowań ~98,5% teoretycznie).",
    },
}


def theoretical_coupon_baseline(coupon_mode: str, max_wait: int = 10) -> dict:
    """Dokładne prawdopodobieństwo trafienia min. 1 dubletu (2/2) w 1 losowaniu i w 10 losowaniach."""
    cfg = COUPON_MODES[coupon_mode]
    n_pairs = cfg["n_pairs"]
    kind = cfg["kind"]

    if kind == "wheel3":
        p_hit = (comb(20, 2) * comb(50, 1) + comb(20, 3)) / comb(70, 3)
        p_triple = comb(20, 3) / comb(70, 3)
    else:
        p_hit = 0.0
        for r in range(1, n_pairs + 1):
            sign = 1 if r % 2 == 1 else -1
            p_hit += sign * comb(n_pairs, r) * (comb(20, 2 * r) / comb(70, 2 * r))
        p_triple = 0.0

    p_in_10 = 1.0 - (1.0 - p_hit) ** max_wait
    expected_gap = (1.0 / p_hit) if p_hit > 0 else 999.0
    exp_coupons_100 = n_pairs * (comb(20, 2) / comb(70, 2)) * 100.0

    return {
        "p_doublet_pct": p_hit * 100.0,
        "p_triple_pct": p_triple * 100.0,
        "p_in_10_pct": p_in_10 * 100.0,
        "expected_gap": expected_gap,
        "exp_coupons_100": exp_coupons_100,
    }


# =====================================================================
# 4. SILNIK PAROWY 2415 (6 STRATEGII PAR + WALK-FORWARD META)
# =====================================================================
U_I, U_J = np.triu_indices(70, k=1)  # 2415 unikalnych par (0..69, a < b)
PAIR_LOOKUP = np.full((70, 70), -1, dtype=np.int32)
PAIR_LOOKUP[U_I, U_J] = np.arange(len(U_I), dtype=np.int32)
PAIR_LOOKUP[U_J, U_I] = np.arange(len(U_I), dtype=np.int32)

POS_I, POS_J = np.triu_indices(20, k=1)  # 190 par pozycji (0..19)

STRATEGY_DESCRIPTIONS = {
    "Pary Pozycyjne T+1": (
        "Testuje wszystkie 190 par pozycji (Poz. A + Poz. B), szukając duetów pozycji, "
        "które najczęściej trafiały RAZEM w kolejnym losowaniu T+1 (bez przerw nocnych)."
    ),
    "Lift Par (EWMA)": (
        "Nadwyżka współwystępowania (Lift) na 2415 parach z wagą wykładniczą — wyłapuje pary "
        "wypadające ostatnio razem częściej, niż wynikałoby z ich pojedynczych trafień."
    ),
    "Pary Markowa T→T+1": (
        "Bezpośrednie przejścia par: wyszukuje pary, które w ciągu dnia najczęściej trafiały "
        "RAZEM w losowaniu T+1 po układach najbardziej zbliżonych do obecnego losowania T."
    ),
    "Gorące Pary": (
        "Łączy świeżą formę pojedynczych liczb (EWMA) z niedawnym wspólnym trafieniem danej pary."
    ),
    "Pary Opóźnione": (
        "Wybiera pary o mocnej bazowej aktywności w szerszym oknie, które obecnie mają "
        "najdłuższą przerwę od ostatniego wspólnego trafienia."
    ),
    "Zespół Par (Hybryda)": (
        "Głosowanie na pełnej macierzy 2415 par łączące 4 komplementarne modele parowe "
        "(Pary Pozycyjne T+1, Lift Par, Pary Markowa, Gorące Pary)."
    ),
}

WINDOWS_TO_TEST = [10, 15, 25, 50, 100]


def _extract_pairs_batch(scores_mat: np.ndarray, coupon_mode: str):
    """
    Z macierzy wyników (T, 2415) wybiera dla każdego kroku zestaw par według coupon_mode
    oraz liczy siłę separacji lidera (Z-score), potrzebną do kalibracji sygnału WEJŚCIA.
    """
    cfg = COUPON_MODES[coupon_mode]
    n_pairs = cfg["n_pairs"]
    kind = cfg["kind"]
    T = scores_mat.shape[0]

    k_cand = 60
    part_idx = np.argpartition(-scores_mat, k_cand, axis=1)[:, :k_cand]
    row_arange = np.arange(T)[:, None]
    part_vals = scores_mat[row_arange, part_idx]
    local_ord = np.argsort(-part_vals, axis=1, kind="mergesort")
    top_idx = part_idx[row_arange, local_ord]
    top_vals = part_vals[row_arange, local_ord]

    bg_med = np.median(top_vals[:, n_pairs:], axis=1)
    bg_std = np.std(top_vals[:, n_pairs:], axis=1) + 1e-6

    chosen = np.zeros((T, n_pairs), dtype=np.int32)
    lead_val = np.zeros(T, dtype=np.float32)

    if kind == "disjoint" and n_pairs == 1:
        chosen[:, 0] = top_idx[:, 0]
        lead_val = top_vals[:, 0]
    elif kind == "disjoint":
        for t in range(T):
            used = set()
            cnt = 0
            s_val = 0.0
            for c in range(k_cand):
                p_id = int(top_idx[t, c])
                a, b = int(U_I[p_id]), int(U_J[p_id])
                if a not in used and b not in used:
                    chosen[t, cnt] = p_id
                    used.add(a)
                    used.add(b)
                    s_val += float(top_vals[t, c])
                    cnt += 1
                    if cnt == n_pairs:
                        break
            if cnt < n_pairs:
                full_ord = np.argsort(-scores_mat[t], kind="mergesort")
                for p_id in full_ord:
                    a, b = int(U_I[p_id]), int(U_J[p_id])
                    if a not in used and b not in used:
                        chosen[t, cnt] = int(p_id)
                        used.add(a)
                        used.add(b)
                        s_val += float(scores_mat[t, p_id])
                        cnt += 1
                        if cnt == n_pairs:
                            break
            lead_val[t] = s_val / n_pairs
    else:
        # kind == "wheel3": wektoryzowane szukanie 3. kuli maksymalizującej sumę par (a,c) + (b,c)
        p0_arr = top_idx[:, 0]
        a_arr = U_I[p0_arr]
        b_arr = U_J[p0_arr]
        for t in range(T):
            a, b = int(a_arr[t]), int(b_arr[t])
            row_s = scores_mat[t]
            idx_ac = np.maximum(PAIR_LOOKUP[a], 0)
            idx_bc = np.maximum(PAIR_LOOKUP[b], 0)
            sums_c = row_s[idx_ac] + row_s[idx_bc]
            sums_c[a] = -1e18
            sums_c[b] = -1e18
            best_c = int(np.argmax(sums_c))
            tri = sorted((a, b, best_c))
            p_ab = PAIR_LOOKUP[tri[0], tri[1]]
            p_ac = PAIR_LOOKUP[tri[0], tri[2]]
            p_bc = PAIR_LOOKUP[tri[1], tri[2]]
            chosen[t, 0], chosen[t, 1], chosen[t, 2] = p_ab, p_ac, p_bc
            lead_val[t] = float(row_s[p_ab] + row_s[p_ac] + row_s[p_bc]) / 3.0

    sep_strength = ((lead_val - bg_med) / bg_std).astype(np.float32)
    return chosen, sep_strength


def _compute_calibrated_signal(sep_strength: np.ndarray, lookback: int = 80, z_cut: float = 0.38) -> np.ndarray:
    """
    Szybki, bezwyciekowy sygnał WEJŚCIA dla dowolnej strategii (w tym Par Opóźnionych!):
    Sygnał = True, gdy bieżąca siła separacji przekracza (średnia + 0.38*SD) z ostatnich 80 losowań
    (odpowiednik górnych ~35% najsilniejszych układów danej strategii).
    """
    T = len(sep_strength)
    if T == 0:
        return np.zeros(0, dtype=bool)
    arr = sep_strength.astype(np.float64)
    cs = np.concatenate(([0.0], np.cumsum(arr)))
    cs2 = np.concatenate(([0.0], np.cumsum(arr * arr)))
    idx = np.arange(T)
    starts = np.maximum(0, idx - lookback)
    cnt = np.maximum(1, idx - starts)
    mean_prev = (cs[idx] - cs[starts]) / cnt
    var_prev = np.maximum(0.0, (cs2[idx] - cs2[starts]) / cnt - mean_prev * mean_prev)
    thr = mean_prev + z_cut * np.sqrt(var_prev)
    thr[: min(5, T)] = 0.0
    return (arr >= thr) & (arr > 0.0)


def _apply_hold_series_pairs(
    raw_pairs_all: np.ndarray,
    raw_signals_all: np.ndarray,
    target_BP: np.ndarray,
    target_B: np.ndarray,
    eval_session_ids: np.ndarray,
    latest_session_id: int,
    eval_target_ids: list,
    hold_n: int,
    coupon_mode: str,
):
    """
    Symuluje tryb gry serią na zestawach par (1, 3 lub 5 par).
    Sygnał WEJŚCIA jest kotwiczony na starcie serii.
    """
    n_eval, n_pairs = raw_pairs_all.shape[0] - 1, raw_pairs_all.shape[1]
    is_wheel3 = COUPON_MODES[coupon_mode]["kind"] == "wheel3"

    if hold_n <= 1 or n_eval == 0:
        eff_pairs = raw_pairs_all[:-1]
        eff_sigs = raw_signals_all[:-1]
        live_p_idx = raw_pairs_all[-1]
        live_sig = bool(raw_signals_all[-1])
        series_state = {"mode_hold": 1, "step": 1, "locked": False, "locked_from_id": ""}
    else:
        eff_pairs = np.zeros((n_eval, n_pairs), dtype=np.int32)
        eff_sigs = np.zeros(n_eval, dtype=bool)

        curr_p = None
        curr_sig = False
        steps_used = 0
        locked_from = ""
        prev_sess = -1

        for i in range(n_eval):
            sess = int(eval_session_ids[i])
            if sess != prev_sess or curr_p is None or steps_used >= hold_n:
                curr_p = raw_pairs_all[i].copy()
                curr_sig = bool(raw_signals_all[i])
                steps_used = 0
                locked_from = eval_target_ids[i]
                prev_sess = sess

            eff_pairs[i] = curr_p
            eff_sigs[i] = curr_sig
            won_here = int(target_BP[i, curr_p].sum())
            steps_used += 1

            if won_here >= 1:
                curr_p = None
                steps_used = 0

        if int(latest_session_id) != prev_sess or curr_p is None or steps_used >= hold_n:
            live_p_idx = raw_pairs_all[-1]
            live_sig = bool(raw_signals_all[-1])
            series_state = {"mode_hold": hold_n, "step": 1, "locked": False, "locked_from_id": "Nowa seria"}
        else:
            live_p_idx = curr_p
            live_sig = curr_sig
            series_state = {
                "mode_hold": hold_n,
                "step": steps_used + 1,
                "locked": True,
                "locked_from_id": locked_from,
            }

    if n_eval > 0:
        row_idx = np.repeat(np.arange(n_eval), n_pairs)
        pair_hits_mat = target_BP[row_idx, eff_pairs.ravel()].reshape(n_eval, n_pairs)
        won_pairs_count = pair_hits_mat.sum(axis=1).astype(np.int32)

        a_idx = U_I[eff_pairs]
        b_idx = U_J[eff_pairs]
        ball_hits_per_pair = target_B[row_idx, a_idx.ravel()].reshape(n_eval, n_pairs) + target_B[
            row_idx, b_idx.ravel()
        ].reshape(n_eval, n_pairs)

        has_any_ball = (ball_hits_per_pair >= 1).any(axis=1).astype(np.int32)
        if is_wheel3:
            map_level = np.where(won_pairs_count >= 3, 3, np.where(won_pairs_count >= 1, 2, has_any_ball))
        else:
            map_level = np.where(won_pairs_count >= 2, 3, np.where(won_pairs_count == 1, 2, has_any_ball))
    else:
        won_pairs_count = np.array([], dtype=np.int32)
        map_level = np.array([], dtype=np.int32)

    live_pairs = [(int(U_I[p]) + 1, int(U_J[p]) + 1) for p in live_p_idx]
    return eff_pairs, eff_sigs, won_pairs_count, map_level, live_pairs, live_sig, series_state


def _compute_metrics_pairs(
    won_pairs_count: np.ndarray,
    signal_mask: np.ndarray,
    session_ids_arr: np.ndarray,
    max_wait: int = 10,
    latest_session_id: int = None,
) -> dict:
    """
    Oblicza metryki w izolowanych sesjach dziennych dla dowolnego trybu par (1, 3 lub 5 par).
    Dynamiczne okno formy (Ost. 100 dla prób <=400, Ost. 300 dla dłuższych) usuwa podwójne liczenie.
    """
    n = len(won_pairs_count)
    recent_len = 100 if n <= 400 else 300
    if n == 0:
        return {
            "eval_draws": 0,
            "hit_draws": 0,
            "hit_pct": 0.0,
            "recent_len": recent_len,
            "recent_pct": 0.0,
            "multi_hit_draws": 0,
            "total_won_coupons": 0,
            "win10_pct": 0.0,
            "cycles_le10_pct": 0.0,
            "p90_dry": 0.0,
            "max_dry_streak": 0,
            "avg_gap": 0.0,
            "current_dry_streak": 0,
            "is_fresh_day": False,
            "signal_draws": 0,
            "signal_pct_draws": 0.0,
            "signal_hit_pct": 0.0,
            "quality_score": 0.0,
        }

    is_hit = won_pairs_count >= 1
    hit_draws = int(is_hit.sum())
    hit_pct = hit_draws / n * 100.0
    recent_pct = float(is_hit[-min(recent_len, n) :].mean() * 100.0)
    multi_hit_draws = int((won_pairs_count >= 2).sum())
    total_won_coupons = int(won_pairs_count.sum())

    change_pts = np.flatnonzero(np.diff(session_ids_arr) != 0) + 1
    boundaries = np.concatenate(([0], change_pts, [n]))

    total_win10 = 0
    hit_win10 = 0
    all_waits = []
    all_dry_streaks = []

    for b_idx in range(len(boundaries) - 1):
        s_start, s_end = int(boundaries[b_idx]), int(boundaries[b_idx + 1])
        seg = is_hit[s_start:s_end]
        seg_len = len(seg)

        if seg_len >= max_wait:
            cs = np.concatenate(([0], np.cumsum(seg.astype(np.int32))))
            w_sums = cs[max_wait:] - cs[:-max_wait]
            total_win10 += len(w_sums)
            hit_win10 += int((w_sums >= 1).sum())

        hit_indices = np.flatnonzero(seg)
        if len(hit_indices) == 0:
            all_dry_streaks.append(seg_len)
        else:
            first_wait = int(hit_indices[0] + 1)
            between = [int(d) for d in np.diff(hit_indices)] if len(hit_indices) > 1 else []
            all_waits.extend([first_wait] + between)
            tail_dry = int(seg_len - 1 - hit_indices[-1])
            all_dry_streaks.extend([int(hit_indices[0])] + [d - 1 for d in between] + [tail_dry])

    win10_pct = (hit_win10 / total_win10 * 100.0) if total_win10 > 0 else (100.0 if hit_draws > 0 else 0.0)
    if all_waits:
        cycles_le10_pct = sum(1 for w in all_waits if w <= max_wait) / len(all_waits) * 100.0
        avg_gap = float(np.mean(all_waits))
    else:
        cycles_le10_pct = 0.0
        avg_gap = float(max(all_dry_streaks)) if all_dry_streaks else float(n)

    max_dry = int(max(all_dry_streaks)) if all_dry_streaks else 0
    p90_dry = float(np.percentile(all_dry_streaks, 90)) if all_dry_streaks else 0.0

    is_fresh_day = (latest_session_id is not None) and (int(session_ids_arr[-1]) != int(latest_session_id))
    if is_fresh_day:
        current_dry = 0
    else:
        last_start = int(boundaries[-2])
        last_seg = is_hit[last_start:n]
        last_hits = np.flatnonzero(last_seg)
        current_dry = int(len(last_seg) - 1 - last_hits[-1]) if len(last_hits) > 0 else len(last_seg)

    sig_cnt = int(signal_mask.sum())
    sig_hit_pct = float(is_hit[signal_mask].mean() * 100.0) if sig_cnt > 0 else 0.0

    p90_penalty = max(0.0, (p90_dry - max_wait) * 0.20)
    quality_score = (
        hit_pct * 3.4
        + recent_pct * 0.45
        + win10_pct * 0.40
        + cycles_le10_pct * 0.15
        - p90_penalty
    )

    return {
        "eval_draws": n,
        "hit_draws": hit_draws,
        "hit_pct": hit_pct,
        "recent_len": recent_len,
        "recent_pct": recent_pct,
        "multi_hit_draws": multi_hit_draws,
        "total_won_coupons": total_won_coupons,
        "win10_pct": win10_pct,
        "cycles_le10_pct": cycles_le10_pct,
        "p90_dry": p90_dry,
        "max_dry_streak": max_dry,
        "avg_gap": avg_gap,
        "current_dry_streak": current_dry,
        "is_fresh_day": is_fresh_day,
        "signal_draws": sig_cnt,
        "signal_pct_draws": (sig_cnt / n * 100.0) if n > 0 else 0.0,
        "signal_hit_pct": sig_hit_pct,
        "quality_score": quality_score,
    }


def _normalize_rows(mat: np.ndarray) -> np.ndarray:
    r_min = mat.min(axis=1, keepdims=True)
    r_max = mat.max(axis=1, keepdims=True)
    return (mat - r_min) / (r_max - r_min + 1e-6)


@st.cache_data(ttl=90, show_spinner=False)
def run_full_backtest_v3(
    numbers_tuple: tuple,
    draw_ids_tuple: tuple,
    draw_times_tuple: tuple,
    coupon_mode: str = "1 para",
    target_eval_draws: int = 1200,
    max_wait: int = 10,
    hold_n: int = 1,
):
    numbers_lists = [list(x) for x in numbers_tuple]
    n_draws = len(numbers_lists)

    valid_trans, break_reasons, session_ids = analyze_sessions(draw_ids_tuple, draw_times_tuple)

    P = np.array(numbers_lists, dtype=np.int32) - 1
    B = np.zeros((n_draws, 70), dtype=np.int32)
    B[np.repeat(np.arange(n_draws), 20), P.ravel()] = 1
    B_f32 = B.astype(np.float32)

    BP = (B[:, U_I] & B[:, U_J]).astype(np.float32)

    R_pos = np.zeros((max(n_draws - 1, 0), 20), dtype=np.int32)
    if n_draws > 1:
        R_pos = (
            B[np.repeat(np.arange(1, n_draws), 20), P[:-1].ravel()].reshape(n_draws - 1, 20)
            * valid_trans[:, None].astype(np.int32)
        )
    R_pos_pair = (R_pos[:, POS_I] & R_pos[:, POS_J]).astype(np.int32)

    cs_R_pos = np.vstack([np.zeros((1, 20), dtype=np.int32), np.cumsum(R_pos, axis=0)])
    cs_R_pos_pair = np.vstack([np.zeros((1, 190), dtype=np.int32), np.cumsum(R_pos_pair, axis=0)])

    ewma_R_pos = np.zeros((n_draws, 20), dtype=np.float32)
    ewma_R_pair = np.zeros((n_draws, 190), dtype=np.float32)
    for t in range(1, n_draws):
        if valid_trans[t - 1]:
            ewma_R_pos[t] = 0.22 * R_pos[t - 1] + 0.78 * ewma_R_pos[t - 1]
            ewma_R_pair[t] = 0.22 * R_pos_pair[t - 1] + 0.78 * ewma_R_pair[t - 1]
        else:
            ewma_R_pos[t] = 0.85 * ewma_R_pos[t - 1]
            ewma_R_pair[t] = 0.85 * ewma_R_pair[t - 1]

    pair_gaps = np.zeros((n_draws, 2415), dtype=np.float32)
    cur_pg = np.zeros(2415, dtype=np.float32)
    for t in range(n_draws):
        cur_pg = np.where(BP[t] > 0.5, 0.0, cur_pg + 1.0)
        pair_gaps[t] = cur_pg

    cs_BP = np.vstack([np.zeros((1, 2415), dtype=np.float32), np.cumsum(BP, axis=0)])

    overlap_mat = B_f32 @ B_f32.T
    valid_f32 = valid_trans.astype(np.float32)

    available_windows = [w for w in WINDOWS_TO_TEST if w < n_draws - 20]
    if not available_windows:
        available_windows = [max(5, n_draws // 4)]
    max_w = max(available_windows)

    min_start = max_w + 1
    if n_draws - 2 < min_start:
        min_start = max(1, available_windows[0] + 1)

    candidate_ts = np.arange(min_start, n_draws - 1, dtype=np.int32)
    valid_candidate_ts = candidate_ts[valid_trans[candidate_ts]]

    if len(valid_candidate_ts) > target_eval_draws:
        eval_ts = valid_candidate_ts[-target_eval_draws:]
    else:
        eval_ts = valid_candidate_ts

    n_eval = len(eval_ts)
    all_pred_ts = np.append(eval_ts, n_draws - 1)
    n_all = len(all_pred_ts)

    if n_eval > 0:
        span_reasons = break_reasons[int(eval_ts[0]) : int(eval_ts[-1]) + 1]
        excluded_nights = sum(1 for r in span_reasons if r == "night")
        excluded_gaps = sum(1 for r in span_reasons if r == "gap")
    else:
        excluded_nights, excluded_gaps = 0, 0

    eval_target_indices = eval_ts + 1
    eval_target_ids = [draw_ids_tuple[i] for i in eval_target_indices]
    eval_session_ids = session_ids[eval_target_indices]
    latest_session_id = int(session_ids[-1])

    target_BP = BP[eval_target_indices]
    target_B = B[eval_target_indices]

    P_pred = P[all_pred_ts]
    pos_ball_a = P_pred[:, POS_I]
    pos_ball_b = P_pred[:, POS_J]
    pos_to_pair_id = PAIR_LOOKUP[pos_ball_a, pos_ball_b]
    all_rows_arange = np.arange(n_all)[:, None]

    ewma_BP_fast = np.zeros_like(BP)
    ewma_BP_fast[0] = BP[0]
    for t in range(1, n_draws):
        ewma_BP_fast[t] = 0.14 * BP[t] + 0.86 * ewma_BP_fast[t - 1]
    ewma_BP_fast_pred = ewma_BP_fast[all_pred_ts]
    gaps_pred = pair_gaps[all_pred_ts]

    summary_rows = []
    details_store = {}
    all_combo_keys = []

    for W in available_windows:
        alpha = np.float32(2.0 / (W + 1.0))
        one_m_a = np.float32(1.0 - alpha)

        ewma_B = np.zeros((n_draws, 70), dtype=np.float32)
        ewma_BP = np.zeros_like(BP)
        ewma_B[0] = B_f32[0]
        ewma_BP[0] = BP[0]
        for t in range(1, n_draws):
            ewma_B[t] = alpha * B_f32[t] + one_m_a * ewma_B[t - 1]
            ewma_BP[t] = alpha * BP[t] + one_m_a * ewma_BP[t - 1]

        ewma_B_pred = ewma_B[all_pred_ts]
        ewma_BP_pred = ewma_BP[all_pred_ts]

        # S1: Pary Pozycyjne T+1 (190 par pozycji -> 2415 par)
        r_starts = np.maximum(0, all_pred_ts - (W - 1))
        pos_pair_hits = (cs_R_pos_pair[all_pred_ts] - cs_R_pos_pair[r_starts]).astype(np.float32)
        pos_single_hits = (cs_R_pos[all_pred_ts] - cs_R_pos[r_starts]).astype(np.float32)
        pos_pair_comp = (
            pos_pair_hits
            + 0.08 * ewma_R_pair[all_pred_ts]
            + 0.015 * (pos_single_hits[:, POS_I] + pos_single_hits[:, POS_J])
            + 0.002 * (ewma_R_pos[all_pred_ts][:, POS_I] + ewma_R_pos[all_pred_ts][:, POS_J])
        )
        s1_scores = np.full((n_all, 2415), -1.0, dtype=np.float32)
        s1_scores[all_rows_arange, pos_to_pair_id] = pos_pair_comp

        # S2: Lift Par (Ko-występowanie EWMA minus oczekiwany iloczyn)
        expected_joint = ewma_B_pred[:, U_I] * ewma_B_pred[:, U_J] * np.float32((19.0 / 69.0) / (20.0 / 70.0))
        win_bp_freq = (cs_BP[all_pred_ts + 1] - cs_BP[all_pred_ts + 1 - W]) / np.float32(W)
        s2_scores = (ewma_BP_pred - 0.55 * expected_joint) + 0.35 * win_bp_freq

        # S3: Pary Markowa T->T+1
        W_mat = np.zeros((n_all, n_draws - 1), dtype=np.float32)
        for idx_p, t in enumerate(all_pred_ts):
            t_i = int(t)
            s0 = max(0, t_i - W)
            W_mat[idx_p, s0:t_i] = overlap_mat[t_i, s0:t_i] * valid_f32[s0:t_i]
        s3_scores = W_mat @ BP[1:]

        # S4: Gorące Pary
        s4_scores = (ewma_B_pred[:, U_I] * ewma_B_pred[:, U_J]) + 0.45 * ewma_BP_fast_pred

        # S5: Pary Opóźnione
        base_w = min(max(W * 2, 60), min_start)
        base_pair_freq = (cs_BP[all_pred_ts + 1] - cs_BP[all_pred_ts + 1 - base_w]) / np.float32(base_w)
        gap_norm = gaps_pred / (gaps_pred.max(axis=1, keepdims=True) + 1e-6)
        freq_norm = base_pair_freq / (base_pair_freq.max(axis=1, keepdims=True) + 1e-6)
        s5_scores = gap_norm * (0.35 + 0.65 * freq_norm)

        # S6: Zespół Par (Hybryda 2415)
        s1_pos_only = np.maximum(s1_scores, 0.0)
        s1_n = s1_pos_only / (s1_pos_only.max(axis=1, keepdims=True) + 1e-6)
        s2_n = _normalize_rows(s2_scores)
        s3_n = _normalize_rows(s3_scores)
        s4_n = _normalize_rows(s4_scores)
        s6_scores = 0.28 * s1_n + 0.27 * s2_n + 0.25 * s3_n + 0.20 * s4_n

        strat_score_map = {
            "Pary Pozycyjne T+1": s1_scores,
            "Lift Par (EWMA)": s2_scores,
            "Pary Markowa T→T+1": s3_scores,
            "Gorące Pary": s4_scores,
            "Pary Opóźnione": s5_scores,
            "Zespół Par (Hybryda)": s6_scores,
        }

        for strat_name, sc_mat in strat_score_map.items():
            raw_pairs, sep_strength = _extract_pairs_batch(sc_mat, coupon_mode=coupon_mode)
            raw_signals = _compute_calibrated_signal(sep_strength, lookback=80, z_cut=0.38)

            eff_pairs, eff_sigs, won_cnt, map_lvl, live_pairs, live_sig, s_state = _apply_hold_series_pairs(
                raw_pairs_all=raw_pairs,
                raw_signals_all=raw_signals,
                target_BP=target_BP,
                target_B=target_B,
                eval_session_ids=eval_session_ids,
                latest_session_id=latest_session_id,
                eval_target_ids=eval_target_ids,
                hold_n=hold_n,
                coupon_mode=coupon_mode,
            )

            metrics = _compute_metrics_pairs(
                won_pairs_count=won_cnt,
                signal_mask=eff_sigs,
                session_ids_arr=eval_session_ids,
                max_wait=max_wait,
                latest_session_id=latest_session_id,
            )

            recent_col_name = f"Ost. {metrics['recent_len']} %"
            summary_rows.append(
                {
                    "System": strat_name,
                    "Zakres (W)": W,
                    "Traf. los.": metrics["hit_draws"],
                    "Trafność %": round(metrics["hit_pct"], 2),
                    recent_col_name: round(metrics["recent_pct"], 1),
                    "Sygnał WEJ. %": round(metrics["signal_hit_pct"], 1),
                    "Okno ≤10 %": round(metrics["win10_pct"], 1),
                    "P90 przerwy": round(metrics["p90_dry"], 1),
                    "Maks. przerwa": metrics["max_dry_streak"],
                    "Kupony 2/2": metrics["total_won_coupons"],
                    "Indeks Jakości": round(metrics["quality_score"], 2),
                }
            )
            key = (strat_name, W)
            all_combo_keys.append(key)
            details_store[key] = {
                "won_pairs_count": won_cnt,
                "map_level": map_lvl,
                "eff_pairs": eff_pairs,
                "live_pairs": live_pairs,
                "metrics": metrics,
                "signal_mask": eff_sigs,
                "live_signal": live_sig,
                "series_state": s_state,
            }

    # Kroczący Meta-Algorytm (Walk-Forward OOS — bez podglądania przyszłości)
    wf_info = None
    if n_eval >= 260 and all_combo_keys:
        train_len = 200
        step_len = 25
        n_oos = n_eval - train_len
        wf_won = np.zeros(n_oos, dtype=np.int32)
        wf_sig = np.zeros(n_oos, dtype=bool)
        wf_sess = eval_session_ids[train_len:]

        hit_mat = np.vstack([(details_store[k]["won_pairs_count"] >= 1).astype(np.float32) for k in all_combo_keys])
        cs_hit = np.hstack([np.zeros((len(all_combo_keys), 1), dtype=np.float32), np.cumsum(hit_mat, axis=1)])

        for start_o in range(0, n_oos, step_len):
            end_o = min(n_oos, start_o + step_len)
            tr_end = train_len + start_o
            tr_start = tr_end - train_len
            tr_scores = cs_hit[:, tr_end] - cs_hit[:, tr_start]
            chosen_key = all_combo_keys[int(np.argmax(tr_scores))]
            d_c = details_store[chosen_key]
            wf_won[start_o:end_o] = d_c["won_pairs_count"][tr_end : train_len + end_o]
            wf_sig[start_o:end_o] = d_c["signal_mask"][tr_end : train_len + end_o]

        live_tr_scores = cs_hit[:, n_eval] - cs_hit[:, n_eval - train_len]
        live_wf_key = all_combo_keys[int(np.argmax(live_tr_scores))]
        wf_metrics = _compute_metrics_pairs(
            won_pairs_count=wf_won,
            signal_mask=wf_sig,
            session_ids_arr=wf_sess,
            max_wait=max_wait,
            latest_session_id=latest_session_id,
        )
        wf_info = {
            "metrics": wf_metrics,
            "live_key": live_wf_key,
            "n_oos": n_oos,
            "train_len": train_len,
            "step_len": step_len,
        }

    df_summary = (
        pd.DataFrame(summary_rows)
        .sort_values(by=["Indeks Jakości", "Trafność %", "Okno ≤10 %"], ascending=False)
        .reset_index(drop=True)
    )

    eval_break_before = [""] * n_eval
    for i in range(1, n_eval):
        if eval_session_ids[i] != eval_session_ids[i - 1]:
            prev_raw = int(eval_target_indices[i - 1])
            curr_raw = int(eval_target_indices[i])
            between_reasons = break_reasons[prev_raw:curr_raw]
            eval_break_before[i] = "night" if "night" in between_reasons else "gap"

    eval_meta = {
        "target_ids": eval_target_ids,
        "target_times": [draw_times_tuple[i] for i in eval_target_indices],
        "target_sets": [set(numbers_lists[i]) for i in eval_target_indices],
        "session_ids": eval_session_ids,
        "break_before": eval_break_before,
        "excluded_nights": excluded_nights,
        "excluded_gaps": excluded_gaps,
        "latest_session_id": latest_session_id,
        "valid_trans_all": valid_trans,
        "ewma_R_pos_last": ewma_R_pos[-1],
        "ewma_R_pair_last": ewma_R_pair[-1],
        "wf_info": wf_info,
    }

    return df_summary, details_store, eval_meta, n_eval


# =====================================================================
# 5. INTERFEJS APLIKACJI (MOBILE-FIRST, ZERO SELECTBOX)
# =====================================================================
col_head_l, col_head_r = st.columns([3.2, 1.2])
with col_head_l:
    st.markdown("### 🎯 Keno AI Panel v3 (Silnik 2415 Par)")
with col_head_r:
    if st.button("🔄 Odśwież", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

with st.spinner("Pobieram historię do 1500 losowań z wynikikeno.pl..."):
    df, status_msg = fetch_keno_full_history(target_draws=1500)

if df.empty or len(df) < 30:
    st.error(status_msg)
    st.stop()

last_draw = df.iloc[-1]

coupon_mode = st.radio(
    "Pakiet kuponów (cel: dublet 2/2):",
    options=list(COUPON_MODES.keys()),
    index=1,  # domyślnie 3 pary rozłączne (22.05% w 1 los. / 91.7% w 10 los.)
    horizontal=True,
)

c_set1, c_set2 = st.columns([1.05, 1.0])
with c_set1:
    hold_n = st.radio(
        "Tryb gry serią:",
        options=[1, 5, 10],
        index=0,
        horizontal=True,
        format_func=lambda x: "Co los." if x == 1 else f"Seria {x}",
    )
with c_set2:
    eval_depth = st.radio(
        "Zakres autotestu:",
        options=[1200, 600, 300],
        index=0,
        horizontal=True,
        format_func=lambda x: f"{x} los.",
    )

numbers_tuple = tuple(tuple(x) for x in df["numbers_list"].tolist())
draw_ids_tuple = tuple(df["draw_id"].tolist())
draw_times_tuple = tuple(df["draw_time"].tolist())

with st.spinner("Analiza 2415 par × 6 strategii (sesje dzienne, Walk-Forward)..."):
    df_rank, details_store, eval_meta, actual_eval_n = run_full_backtest_v3(
        numbers_tuple=numbers_tuple,
        draw_ids_tuple=draw_ids_tuple,
        draw_times_tuple=draw_times_tuple,
        coupon_mode=coupon_mode,
        target_eval_draws=eval_depth,
        max_wait=10,
        hold_n=hold_n,
    )

st.caption(
    f"{status_msg} • Ostatnie: **#{last_draw['draw_id']}** ({last_draw['draw_time']}) • "
    f"Wykluczono: **{eval_meta['excluded_nights']}** nocy, **{eval_meta['excluded_gaps']}** luk"
)

baseline = theoretical_coupon_baseline(coupon_mode=coupon_mode, max_wait=10)
wf_info = eval_meta["wf_info"]

best_row = df_rank.iloc[0]
best_sys = str(best_row["System"])
best_win = int(best_row["Zakres (W)"])

active_sys, active_win = best_sys, best_win
auto_label = f"Auto ➔ {best_sys} (W={best_win})"
with st.expander(f"⚙️ Algorytm: {auto_label} — stuknij, aby zmienić ręcznie", expanded=False):
    mode_opts = ["🤖 Auto (Lider rankingu)"]
    if wf_info is not None:
        wf_s, wf_w = wf_info["live_key"]
        mode_opts.append(f"🔄 Walk-Forward OOS ({wf_s}, W={wf_w})")
    mode_
