import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import numpy as np
import requests
from bs4 import BeautifulSoup
import re
import datetime

try:
    from zoneinfo import ZoneInfo
except ImportError:
    ZoneInfo = None

st.set_page_config(page_title="Panel Analityczny Keno — Algorytm Zakresów 2–20", layout="wide")


# =====================================================================
# NARZĘDZIA CZASOWE I OBSŁUGA PRZERWY NOCNEJ (23:54 – 06:30)
# =====================================================================
NIGHT_START_MIN = 23 * 60 + 54   # 23:54 — ostatnie losowanie dnia
MORNING_START_MIN = 6 * 60 + 30  # 06:30 — koniec przerwy nocnej


def get_poland_now():
    """Zwraca aktualny czas w Polsce (bezpiecznie również na Windows bez tzdata)."""
    if ZoneInfo is not None:
        try:
            return datetime.datetime.now(ZoneInfo("Europe/Warsaw"))
        except Exception:
            pass
    return datetime.datetime.now()


def parse_time_to_minutes(t_str):
    if not isinstance(t_str, str) or ":" not in t_str:
        return None
    try:
        h, m = map(int, t_str.strip().split(":"))
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except Exception:
        return None
    return None


def is_night_break_active(last_draw_time_str):
    """Sprawdza, czy trwa przerwa nocna (po 23:54 do 06:30) wg zegara lub ostatniego losowania."""
    now_pl = get_poland_now()
    now_min = now_pl.hour * 60 + now_pl.minute
    last_min = parse_time_to_minutes(last_draw_time_str)

    clock_in_break = (now_min >= NIGHT_START_MIN) or (now_min < MORNING_START_MIN)
    last_was_closing = (last_min is not None and last_min >= NIGHT_START_MIN)
    return clock_in_break or last_was_closing, now_pl.strftime("%H:%M")


def compute_valid_transitions(df):
    """
    Oznacza ważne, ciągłe przejścia t -> t+1.
    Wyklucza:
    - przerwę nocną po 23:54 aż do 06:30,
    - przeskoki dnia / luki czasowe > 15 min,
    - braki ciągłości w numerze losowania (draw_id[t+1] - draw_id[t] != 1).
    """
    n = len(df)
    valid = np.zeros(max(0, n - 1), dtype=bool)
    times = [parse_time_to_minutes(t) for t in df["draw_time"].tolist()]
    ids = pd.to_numeric(df["draw_id"], errors="coerce").to_numpy()

    for t in range(n - 1):
        mt = times[t]
        mn = times[t + 1]
        if mt is None or mn is None:
            continue

        # Weryfikacja ciągłości numeru losowania
        if not np.isnan(ids[t]) and not np.isnan(ids[t + 1]):
            if int(ids[t + 1] - ids[t]) != 1:
                continue

        # Wykluczenie przerwy nocnej (po 23:54 brak losowań aż do 06:30)
        if mt >= NIGHT_START_MIN:
            continue
        if mt < MORNING_START_MIN or mn < MORNING_START_MIN:
            continue

        diff = mn - mt
        # Standardowy odstęp to 4 minuty (tolerancja 1..15 min wyklucza przerwę nocną i długie awarie)
        if 1 <= diff <= 15 and mn <= NIGHT_START_MIN:
            valid[t] = True

    return valid


# =====================================================================
# POBIERANIE HISTORII (1500+ LOSOWAŃ)
# =====================================================================
@st.cache_data(ttl=60)
def fetch_keno_full_history(target_draws=1650):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
        )
    }
    session = requests.Session()
    session.headers.update(headers)

    records = []
    seen_ids = set()

    urls = ["https://wynikikeno.pl/"]
    now = get_poland_now()
    # 9 dni wstecz zapewnia bezpieczny zapas > 1500 losowań (ok. 261 losowań dziennie)
    for days_back in range(0, 9):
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
                prefix_text = full_text[prefix_start:match.start()]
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
                    seen_ids.add(draw_id)
                    keno_sorted = sorted(unique_nums)
                    rec = {
                        "draw_id": draw_id,
                        "draw_time": draw_time,
                        "numbers_list": keno_sorted,
                        "numbers_set": set(keno_sorted),
                    }
                    for i in range(20):
                        rec[f"pos_{i+1}"] = keno_sorted[i]
                    records.append(rec)

        except Exception:
            continue

    if records:
        df = pd.DataFrame(records)
        df["nr_int"] = pd.to_numeric(df["draw_id"], errors="coerce")
        df = df.sort_values(by="nr_int").drop(columns=["nr_int"]).reset_index(drop=True)
        return df, f"🟢 Załadowano {len(df)} autentycznych losowań Keno"

    return pd.DataFrame(), "Nie udało się pobrać danych archiwalnych."


# =====================================================================
# SILNIK ALGORYTMU: BACKTEST ZAKRESÓW 2..20 NA 1500 LOSOWANIACH
# =====================================================================
def compute_gap_stats(hit_bools):
    """Wylicza aktualny, średni, medianowy i maksymalny odstęp między trafieniami."""
    n = len(hit_bools)
    if n == 0:
        return {
            "current_gap": 0,
            "avg_gap": 0.0,
            "median_gap": 0.0,
            "max_gap": 0,
            "current_streak": 0,
            "inter_gaps": [],
        }

    hit_indices = np.where(hit_bools)[0]
    if len(hit_indices) == 0:
        return {
            "current_gap": n,
            "avg_gap": float(n),
            "median_gap": float(n),
            "max_gap": n,
            "current_streak": 0,
            "inter_gaps": [],
        }

    current_gap = int((n - 1) - hit_indices[-1])
    inter_gaps = (np.diff(hit_indices) - 1) if len(hit_indices) >= 2 else np.array([], dtype=int)

    leading_gap = int(hit_indices[0])
    all_dry_spells = list(inter_gaps) + [leading_gap, current_gap]
    max_gap = int(max(all_dry_spells)) if all_dry_spells else 0

    avg_gap = float(np.mean(inter_gaps)) if len(inter_gaps) > 0 else float(current_gap)
    median_gap = float(np.median(inter_gaps)) if len(inter_gaps) > 0 else float(current_gap)

    streak = 0
    for val in reversed(hit_bools):
        if val:
            streak += 1
        else:
            break

    return {
        "current_gap": current_gap,
        "avg_gap": round(avg_gap, 2),
        "median_gap": round(median_gap, 1),
        "max_gap": max_gap,
        "current_streak": streak,
        "inter_gaps": inter_gaps.tolist(),
    }


@st.cache_data(ttl=60)
def run_ranges_algorithm(df_input, history_limit=1500, min_w=2, max_w=20):
    """
    Przeprowadza pełny backtest zakresów W = min_w..max_w na ostatnich `history_limit`
    ważnych przejściach (z pominięciem przerwy nocnej 23:54–06:30).
    """
    n = len(df_input)
    valid_trans = compute_valid_transitions(df_input)
    excluded_count = int((~valid_trans).sum())

    nums_matrix = np.array(df_input["numbers_list"].tolist(), dtype=np.int32)
    sets_list = df_input["numbers_set"].tolist()
    draw_ids = df_input["draw_id"].tolist()
    draw_times = df_input["draw_time"].tolist()

    # Skompresowana macierz wyłącznie WAŻNYCH przejść (pomija przejścia nocne 23:54 -> 06:30)
    valid_k_indices = np.where(valid_trans)[0]
    num_valid_total = len(valid_k_indices)

    if num_valid_total < max_w:
        return pd.DataFrame(), {}, excluded_count, 0

    H_valid = np.zeros((num_valid_total, 20), dtype=np.int32)
    for v_i, k in enumerate(valid_k_indices):
        nxt_set = sets_list[k + 1]
        row_nums = nums_matrix[k]
        for p in range(20):
            if row_nums[p] in nxt_set:
                H_valid[v_i, p] = 1

    # Sumy prefiksowe ważnych przejść
    P_valid = np.vstack([np.zeros((1, 20), dtype=np.int32), np.cumsum(H_valid, axis=0)])
    # V_pref[t] = liczba ważnych przejść o indeksie k < t
    V_pref = np.concatenate([[0], np.cumsum(valid_trans.astype(np.int32))])

    # Indeksy ewaluacyjne t: ważne przejścia t -> t+1, przed którymi istnieje co najmniej (max_w - 1) ważnych przejść
    eligible_t = [int(k) for k in valid_k_indices if V_pref[k] >= (max_w - 1)]
    eval_indices = eligible_t[-history_limit:]
    num_eval = len(eval_indices)

    if num_eval == 0:
        return pd.DataFrame(), {}, excluded_count, 0

    pos_indices = np.arange(20)
    results = []
    details_by_range = {}

    # Wartości teoretyczne dla 2 liczb z 70 (losowanych 20)
    THEO_2OF2 = (20 / 70) * (19 / 69) * 100.0  # ~7.8675%
    THEO_SINGLE = (20 / 70) * 100.0             # ~28.5714%

    for W in range(min_w, max_w + 1):
        win_steps = W - 1  # liczba ważnych przejść w oknie W losowań
        hits_arr = np.zeros(num_eval, dtype=np.int32)
        picks_log = []

        for idx_i, t in enumerate(eval_indices):
            v_pos = int(V_pref[t])

            # Trafienia pozycji w ostatnich (W - 1) ważnych przejściach przed t
            win_hits = P_valid[v_pos] - P_valid[v_pos - win_steps]

            # Długoterminowy tie-breaker (ostatnie max `history_limit` ważnych przejść przed t)
            lt_start = max(0, v_pos - history_limit)
            lt_hits = P_valid[v_pos] - P_valid[lt_start]

            # Ranking pozycji: najpierw win_hits malejąco, potem lt_hits malejąco, potem numer pozycji rosnąco
            order = np.lexsort((pos_indices, -lt_hits, -win_hits))
            p1, p2 = int(order[0]), int(order[1])
            b1, b2 = int(nums_matrix[t, p1]), int(nums_matrix[t, p2])

            nxt_set = sets_list[t + 1]
            h1 = 1 if b1 in nxt_set else 0
            h2 = 1 if b2 in nxt_set else 0
            c = h1 + h2
            hits_arr[idx_i] = c

            # Zapisujemy log ostatnich 40 kroków do podglądu historii trafień i odstępów
            if idx_i >= num_eval - 40:
                picks_log.append({
                    "Nr źródłowy": draw_ids[t],
                    "Czas": draw_times[t],
                    "Cel (T+1)": draw_ids[t + 1],
                    "Czas T+1": draw_times[t + 1],
                    "Pozycje": f"P{p1+1:02d}, P{p2+1:02d}",
                    "Wybrane 2 liczby": f"{b1:02d}, {b2:02d}",
                    "Trafiono": f"{c}/2",
                    "raw_hits": c,
                })

        hit_2 = (hits_arr == 2)
        hit_ge1 = (hits_arr >= 1)
        hit_1 = (hits_arr == 1)
        hit_0 = (hits_arr == 0)

        cnt_2 = int(hit_2.sum())
        cnt_ge1 = int(hit_ge1.sum())
        cnt_1 = int(hit_1.sum())
        cnt_0 = int(hit_0.sum())
        total_balls_hit = int(hits_arr.sum())

        pct_2 = (cnt_2 / num_eval) * 100.0
        pct_ge1 = (cnt_ge1 / num_eval) * 100.0
        pct_single = (total_balls_hit / (2 * num_eval)) * 100.0

        # Indeks jakości (100 = poziom teoretyczny; >100 = powyżej średniej losowej w badanym okresie)
        score = (0.60 * (pct_2 / THEO_2OF2) + 0.40 * (pct_single / THEO_SINGLE)) * 100.0

        gaps_2 = compute_gap_stats(hit_2)
        gaps_ge1 = compute_gap_stats(hit_ge1)

        # Typ na KOLEJNE losowanie (na bazie ostatniego losowania w tabeli: t_last = n - 1)
        t_last = n - 1
        v_pos_now = int(V_pref[t_last])
        win_hits_now = P_valid[v_pos_now] - P_valid[v_pos_now - win_steps]
        lt_hits_now = P_valid[v_pos_now] - P_valid[max(0, v_pos_now - history_limit)]
        order_now = np.lexsort((pos_indices, -lt_hits_now, -win_hits_now))

        p1_now, p2_now = int(order_now[0]), int(order_now[1])
        b1_now, b2_now = int(nums_matrix[t_last, p1_now]), int(nums_matrix[t_last, p2_now])

        results.append({
            "Zakres": W,
            "Przejść": num_eval,
            "Traf_2z2": cnt_2,
            "Pct_2z2": round(pct_2, 2),
            "Traf_min1z2": cnt_ge1,
            "Pct_min1z2": round(pct_ge1, 2),
            "Traf_1z2": cnt_1,
            "Pudla_0z2": cnt_0,
            "Skut_liczb_pct": round(pct_single, 2),
            "Score": round(score, 2),
            "Akt_odstep_2z2": gaps_2["current_gap"],
            "Sr_odstep_2z2": gaps_2["avg_gap"],
            "Med_odstep_2z2": gaps_2["median_gap"],
            "Max_odstep_2z2": gaps_2["max_gap"],
            "Akt_odstep_1z2": gaps_ge1["current_gap"],
            "Sr_odstep_1z2": gaps_ge1["avg_gap"],
            "Med_odstep_1z2": gaps_ge1["median_gap"],
            "Max_odstep_1z2": gaps_ge1["max_gap"],
            "Seria_min1z2": gaps_ge1["current_streak"],
            "Seria_2z2": gaps_2["current_streak"],
            "Poz_1": p1_now + 1,
            "Poz_2": p2_now + 1,
            "Liczba_1": b1_now,
            "Liczba_2": b2_now,
            "Traf_w_oknie_P1": int(win_hits_now[p1_now]),
            "Traf_w_oknie_P2": int(win_hits_now[p2_now]),
        })

        details_by_range[W] = {
            "hits_arr": hits_arr,
            "picks_log": picks_log,
            "gaps_2": gaps_2,
            "gaps_ge1": gaps_ge1,
        }

    res_df = pd.DataFrame(results)
    return res_df, details_by_range, excluded_count, num_eval


def get_top_ranges_consensus(sorted_df, top_k=3):
    """
    Oblicza konsensus 2 liczb z TOP K najlepszych zakresów (głosowanie ważone wynikiem Score).
    """
    top_slice = sorted_df.head(top_k)
    ball_weights = {}
    ball_sources = {}

    for _, row in top_slice.iterrows():
        w_val = int(row["Zakres"])
        weight_base = float(row["Score"])

        b1, b2 = int(row["Liczba_1"]), int(row["Liczba_2"])
        p1, p2 = int(row["Poz_1"]), int(row["Poz_2"])

        # Lekka przewaga dla pozycji lidera M.1 (1.15x) nad M.2 (1.0x)
        ball_weights[b1] = ball_weights.get(b1, 0.0) + weight_base * 1.15
        ball_weights[b2] = ball_weights.get(b2, 0.0) + weight_base * 1.00

        ball_sources.setdefault(b1, []).append(f"Z{w_val}(P{p1:02d})")
        ball_sources.setdefault(b2, []).append(f"Z{w_val}(P{p2:02d})")

    ranked_balls = sorted(ball_weights.items(), key=lambda x: (-x[1], x[0]))
    top2 = ranked_balls[:2]
    return top2, ball_sources


# =====================================================================
# GŁÓWNY INTERFEJS APLIKACJI
# =====================================================================
df, status_msg = fetch_keno_full_history(target_draws=1650)

col_title, col_refresh = st.columns([4, 1])
with col_title:
    st.title("🎯 Panel Analityczny Keno — Algorytm Zakresów 2–20")
with col_refresh:
    st.write("")
    if st.button("🔄 Odśwież wyniki", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

if df.empty:
    st.error(status_msg)
    st.stop()

last_draw = df.iloc[-1]
numbers_str_last = ", ".join(f"{n:02d}" for n in last_draw["numbers_list"])
night_active, now_pl_str = is_night_break_active(last_draw["draw_time"])

st.caption(f"{status_msg} | Aktualny czas PL: **{now_pl_str}**")
st.info(
    f"Ostatnie losowanie: **#{last_draw['draw_id']}** (godz. **{last_draw['draw_time']}**) | "
    f"Liczby: **{numbers_str_last}**"
)

if night_active:
    st.warning(
        "🌙 **Przerwa nocna w losowaniach Keno (23:54 – 06:30).** "
        "Po godzinie 23:54 nie ma już losowań aż do 06:30. "
        "Przejścia nocne są automatycznie wykluczane z backtestu i statystyk, "
        "a poniższe wskazania stanowią podgląd na podstawie ostatniego zamkniętego losowania."
    )

tab_algo, tab_tables = st.tabs([
    "🤖 Algorytm Wyboru 2 Liczb (Zakresy 2–20 | 1500 losowań)",
    "📋 Podgląd Tabeli 1 i Tabeli Niebieskiej (z pliku bazowego)",
])


# =====================================================================
# ZAKŁADKA 1: NOWY ALGORYTM ZAKRESÓW 2–20 (1500 LOSOWAŃ)
# =====================================================================
with tab_algo:
    res_df, details_by_range, excluded_night, evaluated_n = run_ranges_algorithm(
        df, history_limit=1500, min_w=2, max_w=20
    )

    if res_df.empty:
        st.error("Za mało ciągłych losowań do przetestowania zakresów 2–20.")
        st.stop()

    col_cfg1, col_cfg2 = st.columns([1.3, 1.2])
    with col_cfg1:
        sort_criterion = st.radio(
            "Kryterium wyboru najlepszego zakresu:",
            options=[
                "Indeks jakości (2/2 + skuteczność pojedynczych)",
                "Najwyższa skuteczność pełnych trafień (2/2)",
                "Najwyższa skuteczność trafień min. 1/2",
            ],
            index=0,
            horizontal=False,
        )
    with col_cfg2:
        selection_mode = st.radio(
            "Tryb wyznaczania 2 liczb na kolejne losowanie:",
            options=[
                "Najlepszy pojedynczy zakres (#1 w rankingu)",
                "Konsensus z TOP 3 najlepszych zakresów (ważony)",
            ],
            index=0,
            horizontal=False,
        )

    if sort_criterion.startswith("Indeks"):
        sort_cols = ["Score", "Pct_2z2", "Pct_min1z2"]
    elif sort_criterion.startswith("Najwyższa skuteczność pełnych"):
        sort_cols = ["Pct_2z2", "Score", "Pct_min1z2"]
    else:
        sort_cols = ["Pct_min1z2", "Pct_2z2", "Score"]

    ranked_df = res_df.sort_values(by=sort_cols, ascending=False).reset_index(drop=True)
    ranked_df.insert(0, "Rank", range(1, len(ranked_df) + 1))

    best_row = ranked_df.iloc[0]
    best_W = int(best_row["Zakres"])

    st.caption(
        f"Przeanalizowano **{evaluated_n}** ciągłych przejść z ostatnich 1500 losowań "
        f"(pominięto **{excluded_night}** przejść przez przerwę nocną 23:54–06:30 lub luki w danych)."
    )

    # --- KARTA REKOMENDACJI 2 LICZB ---
    st.divider()
    if selection_mode.startswith("Najlepszy"):
        pick_1, pick_2 = int(best_row["Liczba_1"]), int(best_row["Liczba_2"])
        subtitle_pick = (
            f"Źródło: **Najlepszy Zakres = {best_W}** "
            f"(Pozycje **Poz. {int(best_row['Poz_1']):02d}** oraz **Poz. {int(best_row['Poz_2']):02d}** "
            f"z ostatniego losowania #{last_draw['draw_id']})"
        )
    else:
        top2_consensus, ball_sources = get_top_ranges_consensus(ranked_df, top_k=3)
        pick_1, pick_2 = int(top2_consensus[0][0]), int(top2_consensus[1][0])
        top3_list = ", ".join(str(int(x)) for x in ranked_df["Zakres"].head(3).tolist())
        subtitle_pick = (
            f"Źródło: **Konsensus TOP 3 zakresów ({top3_list})** | "
            f"Liczba {pick_1:02d}: {', '.join(ball_sources[pick_1])} | "
            f"Liczba {pick_2:02d}: {', '.join(ball_sources[pick_2])}"
        )

    st.subheader("🔥 2 liczby wskazane na kolejne losowanie")
    st.markdown(subtitle_pick)

    c_ball1, c_ball2, c_info = st.columns([1, 1, 2])
    ball_card_style = (
        "background: linear-gradient(135deg, #0d253f, #0a4d8c); "
        "border: 2px solid #00aaff; border-radius: 14px; padding: 18px; "
        "text-align: center; box-shadow: 0 0 14px rgba(0, 170, 255, 0.35);"
    )
    with c_ball1:
        st.markdown(
            f"<div style='{ball_card_style}'>"
            f"<div style='font-size:13px; color:#9cd3ff;'>LICZBA #1</div>"
            f"<div style='font-size:48px; font-weight:800; color:#ffffff; line-height:1.1;'>{pick_1:02d}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
    with c_ball2:
        st.markdown(
            f"<div style='{ball_card_style}'>"
            f"<div style='font-size:13px; color:#9cd3ff;'>LICZBA #2</div>"
            f"<div style='font-size:48px; font-weight:800; color:#ffffff; line-height:1.1;'>{pick_2:02d}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )
    with c_info:
        st.metric(
            label=f"Lider rankingu: Zakres {best_W} (Score)",
            value=f"{best_row['Score']:.2f} pkt",
            delta=f"{best_row['Score'] - 100.0:+.2f} pkt vs losowość (100)",
        )
        st.metric(
            label=f"Skuteczność 2/2 | min. 1/2 (Zakres {best_W})",
            value=f"{best_row['Pct_2z2']:.2f}%  |  {best_row['Pct_min1z2']:.2f}%",
            delta=f"Teoria: 7.87% | 49.28%",
            delta_color="off",
        )

    # --- STATYSTYKI I ODSTĘPY OD TRAFIEŃ (DLA WYBRANEGO ZAKRESU) ---
    st.divider()
    inspect_W = st.selectbox(
        "🔍 Szczegółowe statystyki i odstępy od trafień dla zakresu:",
        options=ranked_df["Zakres"].tolist(),
        index=0,
        format_func=lambda w: (
            f"Zakres {w} "
            f"(Rank #{int(ranked_df.loc[ranked_df['Zakres'] == w, 'Rank'].iloc[0])} | "
            f"2/2: {ranked_df.loc[ranked_df['Zakres'] == w, 'Pct_2z2'].iloc[0]:.2f}% | "
            f"min.1/2: {ranked_df.loc[ranked_df['Zakres'] == w, 'Pct_min1z2'].iloc[0]:.2f}%)"
        ),
    )

    insp_row = ranked_df.loc[ranked_df["Zakres"] == inspect_W].iloc[0]

    st.markdown(f"#### ⏱️ Odstępy od trafień — Zakres {inspect_W} (ostatnie {evaluated_n} przejść)")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Aktualny odstęp (2/2)", f"{int(insp_row['Akt_odstep_2z2'])} los.", help="0 oznacza trafienie 2/2 w ostatnim losowaniu")
    m2.metric("Średni odstęp (2/2)", f"{insp_row['Sr_odstep_2z2']:.2f} los.", help=f"Mediana: {insp_row['Med_odstep_2z2']:.1f} los.")
    m3.metric("Maks. odstęp (2/2)", f"{int(insp_row['Max_odstep_2z2'])} los.", help="Najdłuższa seria bez pełnego trafienia 2/2")
    m4.metric("Trafienia 2/2", f"{int(insp_row['Traf_2z2'])} ({insp_row['Pct_2z2']:.2f}%)")

    m5, m6, m7, m8 = st.columns(4)
    m5.metric("Aktualny odstęp (min. 1/2)", f"{int(insp_row['Akt_odstep_1z2'])} los.", help="Ile losowań od jakiegokolwiek trafienia (1/2 lub 2/2)")
    m6.metric("Średni odstęp (min. 1/2)", f"{insp_row['Sr_odstep_1z2']:.2f} los.", help=f"Mediana: {insp_row['Med_odstep_1z2']:.1f} los.")
    m7.metric("Maks. odstęp (min. 1/2)", f"{int(insp_row['Max_odstep_1z2'])} los.", help="Najdłuższa seria samych pudeł 0/2")
    m8.metric(
        "Trafienia min. 1/2 | Seria",
        f"{int(insp_row['Traf_min1z2'])} ({insp_row['Pct_min1z2']:.2f}%)",
        delta=f"Seria trafień: {int(insp_row['Seria_min1z2'])}",
        delta_color="off",
    )

    # --- PEŁNY RANKING ZAKRESÓW 2..20 ---
    st.divider()
    st.subheader("📊 Ranking wszystkich zakresów (2 do 20) — historia 1500 losowań")

    display_df = ranked_df[[
        "Rank", "Zakres", "Score",
        "Traf_2z2", "Pct_2z2",
        "Traf_min1z2", "Pct_min1z2",
        "Skut_liczb_pct",
        "Akt_odstep_2z2", "Sr_odstep_2z2", "Max_odstep_2z2",
        "Akt_odstep_1z2", "Sr_odstep_1z2", "Max_odstep_1z2",
        "Liczba_1", "Liczba_2",
    ]].copy()

    display_df["Proponowane 2 liczby"] = display_df.apply(
        lambda r: f"{int(r['Liczba_1']):02d}, {int(r['Liczba_2']):02d}", axis=1
    )
    display_df = display_df.drop(columns=["Liczba_1", "Liczba_2"])

    st.dataframe(
        display_df,
        column_config={
            "Rank": st.column_config.NumberColumn("#", width="small"),
            "Zakres": st.column_config.NumberColumn("Zakres W", width="small"),
            "Score": st.column_config.NumberColumn("Score", format="%.2f", width="small"),
            "Traf_2z2": st.column_config.NumberColumn("Traf. 2/2", width="small"),
            "Pct_2z2": st.column_config.NumberColumn("% 2/2", format="%.2f%%", width="small"),
            "Traf_min1z2": st.column_config.NumberColumn("Min. 1/2", width="small"),
            "Pct_min1z2": st.column_config.NumberColumn("% min.1/2", format="%.2f%%", width="small"),
            "Skut_liczb_pct": st.column_config.NumberColumn("% liczb", format="%.2f%%", width="small"),
            "Akt_odstep_2z2": st.column_config.NumberColumn("Akt. odst. 2/2", width="small"),
            "Sr_odstep_2z2": st.column_config.NumberColumn("Śr. odst. 2/2", format="%.2f", width="small"),
            "Max_odstep_2z2": st.column_config.NumberColumn("Max odst. 2/2", width="small"),
            "Akt_odstep_1z2": st.column_config.NumberColumn("Akt. odst. 1/2+", width="small"),
            "Sr_odstep_1z2": st.column_config.NumberColumn("Śr. odst. 1/2+", format="%.2f", width="small"),
            "Max_odstep_1z2": st.column_config.NumberColumn("Max odst. 1/2+", width="small"),
            "Proponowane 2 liczby": st.column_config.TextColumn("Typ (2 liczby)", width="small"),
        },
        hide_index=True,
        use_container_width=True,
        height=520,
    )

    # --- WYKRES PORÓWNAWCZY ZAKRESÓW 2..20 ---
    col_ch1, col_ch2 = st.columns(2)
    chart_data = res_df.sort_values("Zakres").set_index("Zakres")
    with col_ch1:
        st.markdown("#### 📈 Skuteczność pełnych trafień 2/2 (%) wg zakresu")
        st.bar_chart(chart_data["Pct_2z2"], use_container_width=True)
    with col_ch2:
        st.markdown("#### 📈 Indeks jakości (Score) wg zakresu")
        st.bar_chart(chart_data["Score"], use_container_width=True)

    # --- OSTATNIE 40 SPRAWDZONYCH LOSOWAŃ DLA WYBRANEGO ZAKRESU ---
    with st.expander(f"📜 Ostatnie 40 przejść i trafień dla Zakresu {inspect_W}", expanded=False):
        log_rows = details_by_range[inspect_W]["picks_log"][::-1]
        df_log = pd.DataFrame(log_rows).drop(columns=["raw_hits"])
        st.dataframe(df_log, hide_index=True, use_container_width=True, height=400)


# =====================================================================
# ZAKŁADKA 2: ORYGINALNA SEKCJA Z PLIKU POCZĄTKOWEGO (TABELA 1 + NIEBIESKA)
# =====================================================================
def render_keno_section(section_id=1, default_top_val=20):
    top_ranges = [2, 3, 5, 10, 11, 15, 20, 25, 30, 50, 100]
    available_top = [opt for opt in top_ranges if opt <= len(df)]
    if not available_top:
        available_top = [len(df)]

    default_top_idx = available_top.index(default_top_val) if default_top_val in available_top else 0

    selected_window = st.radio(
        "1️⃣ Wybierz zakres analizy dla Pierwszej Tabeli:",
        options=available_top,
        index=default_top_idx,
        horizontal=True,
        key=f"top_win_radio_{section_id}",
    )

    df_window = df.tail(selected_window).copy().reset_index(drop=True)
    col_draws, col_stats = st.columns([1.6, 0.9], gap="large")

    with col_draws:
        st.subheader(f"📋 1. Tabela Losowań Keno (ostatnie {selected_window})")
        st.caption("⬜ **Kwadrat**: liczba na pozycji dająca trafienie w T+1 | 🔴 **Czerwone kółko**: trafienie z losowania T-1")

        total_rows = len(df_window)
        table_rows_html = []
        headers_cols_html = "".join([
            f"<th style='padding: 6px 2px; text-align: center; color: #4da6ff; font-size: 11px; width: 30px; border-right: 1px solid #2a2e39;'>{col_i}</th>"
            for col_i in range(1, 21)
        ])

        win_valid = compute_valid_transitions(df_window)

        for idx in range(total_rows - 1, -1, -1):
            row = df_window.iloc[idx]
            d_id = row["draw_id"]
            d_time = row["draw_time"]
            nums = row["numbers_list"]

            next_set = df_window.iloc[idx + 1]["numbers_set"] if (idx + 1 < total_rows and win_valid[idx]) else set()
            prev_set = df_window.iloc[idx - 1]["numbers_set"] if (idx - 1 >= 0 and win_valid[idx - 1]) else set()

            cells_html = []
            for n in nums:
                is_source = (n in next_set)
                is_hit = (n in prev_set)

                if is_source and is_hit:
                    cell_content = (
                        f"<span style='display:inline-flex; align-items:center; justify-content:center; "
                        f"width:26px; height:26px; border:2px solid #ffffff; border-radius:4px; margin:1px; box-sizing:border-box;'>"
                        f"<span style='display:inline-flex; align-items:center; justify-content:center; "
                        f"width:20px; height:20px; border:2px solid #ff3333; border-radius:50%; "
                        f"background-color:rgba(255, 51, 51, 0.3); color:#ff5555; font-weight:bold; font-size:11px; box-sizing:border-box;'>"
                        f"{n:02d}</span></span>"
                    )
                elif is_source:
                    cell_content = (
                        f"<span style='display:inline-flex; align-items:center; justify-content:center; "
                        f"width:26px; height:26px; border:2px solid #ffffff; border-radius:4px; "
                        f"background-color:rgba(255, 255, 255, 0.08); color:#ffffff; font-weight:bold; "
                        f"font-size:11px; margin:1px; box-sizing:border-box;'>{n:02d}</span>"
                    )
                elif is_hit:
                    cell_content = (
                        f"<span style='display:inline-flex; align-items:center; justify-content:center; "
                        f"width:24px; height:24px; border:2px solid #ff3333; border-radius:50%; "
                        f"background-color:rgba(255, 51, 51, 0.25); color:#ff5555; font-weight:bold; "
                        f"font-size:11px; margin:1px; box-sizing:border-box;'>{n:02d}</span>"
                    )
                else:
                    cell_content = f"<span style='color:#a8b0c0; font-size:11px;'>{n:02d}</span>"

                cells_html.append(f"<td style='padding: 4px 2px; text-align: center; border-right: 1px solid #232731;'>{cell_content}</td>")

            row_html = f"""
            <tr style='border-bottom: 1px solid #262a34;'>
                <td style='padding: 6px 6px; font-weight: bold; color: #ffffff; white-space: nowrap; font-size: 11px;'>{d_id}</td>
                <td style='padding: 6px 6px; color: #9da3af; white-space: nowrap; font-size: 11px;'>{d_time}</td>
                {''.join(cells_html)}
            </tr>
            """
            table_rows_html.append(row_html)

        full_html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ margin: 0; padding: 0; background-color: #0e1117; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
                .table-container {{ max-height: 580px; overflow-y: auto; overflow-x: auto; border: 1px solid #333945; border-radius: 8px; }}
                table {{ width: 100%; border-collapse: collapse; }}
                thead {{ position: sticky; top: 0; background-color: #161922; z-index: 10; border-bottom: 2px solid #333945; }}
                th {{ padding: 8px 6px; text-align: left; color: #e6e6e6; font-size: 12px; }}
            </style>
        </head>
        <body>
            <div class="table-container">
                <table>
                    <thead>
                        <tr>
                            <th style="width: 75px;">Nr</th>
                            <th style="width: 55px;">Czas</th>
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
        components.html(full_html, height=600, scrolling=False)

    with col_stats:
        st.subheader(f"📊 1. Analiza pozycji (Trafienia T+1 z {selected_window})")
        sets_list = df_window["numbers_set"].tolist()
        valid_trans_cnt = int(win_valid.sum())

        pos_stats = []
        for i in range(1, 21):
            pos_col = f"pos_{i}"
            pos_values = df_window[pos_col].tolist()
            repeat_t1_count = sum(
                1 for k in range(len(df_window) - 1)
                if win_valid[k] and pos_values[k] in sets_list[k + 1]
            )
            repeat_pct = (repeat_t1_count / valid_trans_cnt * 100.0) if valid_trans_cnt > 0 else 0.0
            series = df_window[pos_col]
            mode_val = series.mode().iloc[0] if not series.empty else "-"
            most_common_cnt = int((series == mode_val).sum()) if not series.empty else 0

            pos_stats.append({
                "orig_pos_num": i,
                "Pozycja": f"Poz. {i:02d}",
                "raw_hits": repeat_t1_count,
                "Trafienia T+1": f"{repeat_t1_count} ({repeat_pct:.1f}%)",
                "Ostatnia": int(last_draw[pos_col]),
                "Najczęstsza": f"{mode_val} (x{most_common_cnt})",
                "Średnia": round(series.mean(), 1),
            })

        df_pos_stats_full = pd.DataFrame(pos_stats).sort_values(
            by="raw_hits", ascending=False, kind="mergesort"
        ).reset_index(drop=True)

        st.dataframe(
            df_pos_stats_full.drop(columns=["raw_hits", "orig_pos_num"]),
            hide_index=True,
            use_container_width=True,
            height=600,
            key=f"pos_stats_tbl_{section_id}",
        )


with tab_tables:
    render_keno_section(section_id=1, default_top_val=20)
