import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import requests
from bs4 import BeautifulSoup
import re
import datetime

st.set_page_config(page_title="Panel Analityczny Keno (Live)", layout="wide")

@st.cache_data(ttl=60)
def fetch_keno_full_history(target_draws=1100):
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    }
    session = requests.Session()
    session.headers.update(headers)
    
    records = []
    seen_ids = set()
    
    urls = ["https://wynikikeno.pl/"]
    now = datetime.datetime.now()
    for days_back in range(0, 6):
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
                block_end = id_matches[idx_m + 1].start() if (idx_m + 1 < len(id_matches)) else min(len(full_text), block_start + 450)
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
                        "numbers_set": set(keno_sorted)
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

# --- POBIERANIE DANYCH ---
df, status_msg = fetch_keno_full_history(target_draws=1100)

st.title("🎯 Panel Analityczny Keno (Stabilizacja Pozycji ⬜ ➔ 🟦)")

if df.empty:
    st.error(status_msg)
    if st.button("Spróbuj ponownie"):
        st.cache_data.clear()
        st.rerun()
    st.stop()

st.caption(status_msg)
last_draw = df.iloc[-1]
numbers_str_last = ", ".join(f"{n:02d}" for n in last_draw["numbers_list"])
st.info(f"Ostatnie losowanie: **#{last_draw['draw_id']}** (godz. **{last_draw['draw_time']}**) | Liczby: **{numbers_str_last}**")


# =====================================================================
# FUNKCJA GENERUJĄCA SEKCJĘ (TABELA 1 + STABILIZOWANA TABELA 2 NIEBIESKA)
# =====================================================================
def render_keno_section(section_id=1, default_top_val=20):
    st.divider()
    
    top_ranges = [11, 15, 20, 25, 30, 50, 100, ]
    available_top = [opt for opt in top_ranges if opt <= len(df)]
    if not available_top:
        available_top = [len(df)]
        
    default_top_idx = available_top.index(15) if default_top_val in available_top else 0

    selected_window = st.radio(
        "1️⃣ Wybierz zakres analizy dla Pierwszej Tabeli:",
        options=available_top,
        index=default_top_idx,
        horizontal=True,
        key=f"top_win_radio_{section_id}"
    )
    
    df_window = df.tail(selected_window).copy().reset_index(drop=True)
    
    col_draws, col_stats = st.columns([1.6, 0.9], gap="large")
    
    # -----------------------------------------------------------------
    # POZIOM 1: TABELA LOSOWAŃ KENO (BIAŁE KWADRATY I CZERWONE KÓŁKA)
    # -----------------------------------------------------------------
    with col_draws:
        st.subheader(f"📋 1. Tabela Losowań Keno (ostatnie {selected_window})")
        st.caption("⬜ **Kwadrat**: liczba na pozycji dająca trafienie w T+1 | 🔴 **Czerwone kółko**: trafienie z losowania T-1")
        
        total_rows = len(df_window)
        table_rows_html = []
        
        headers_cols_html = "".join([
            f"<th style='padding: 6px 2px; text-align: center; color: #4da6ff; font-size: 11px; width: 30px; border-right: 1px solid #2a2e39;'>{col_i}</th>" 
            for col_i in range(1, 21)
        ])

        for idx in range(total_rows - 1, -1, -1):
            row = df_window.iloc[idx]
            d_id = row["draw_id"]
            d_time = row["draw_time"]
            nums = row["numbers_list"]
            
            next_set = df_window.iloc[idx + 1]["numbers_set"] if idx + 1 < total_rows else set()
            prev_set = df_window.iloc[idx - 1]["numbers_set"] if idx - 1 >= 0 else set()
            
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
        total_transitions = len(df_window) - 1
        
        pos_stats = []
        for i in range(1, 21):
            pos_col = f"pos_{i}"
            pos_values = df_window[pos_col].tolist()
            
            repeat_t1_count = 0
            if total_transitions > 0:
                for k in range(total_transitions):
                    val_at_pos = pos_values[k]
                    next_draw_set = sets_list[k + 1]
                    if val_at_pos in next_draw_set:
                        repeat_t1_count += 1
                repeat_pct = (repeat_t1_count / total_transitions) * 100
            else:
                repeat_pct = 0.0

            series = df_window[pos_col]
            if not series.empty:
                mode_val = series.mode().iloc[0]
                most_common_cnt = int((series == mode_val).sum())
            else:
                mode_val = "-"
                most_common_cnt = 0
            
            pos_stats.append({
                "orig_pos_num": i,
                "Pozycja": f"Poz. {i:02d}",
                "raw_hits": repeat_t1_count,
                "Trafienia T+1": f"{repeat_t1_count} ({repeat_pct:.1f}%)",
                "Ostatnia": int(last_draw[pos_col]),
                "Najczęstsza": f"{mode_val} (x{most_common_cnt})",
                "Średnia": round(series.mean(), 1)
            })
            
        df_pos_stats_full = pd.DataFrame(pos_stats).sort_values(
            by="raw_hits", ascending=False, kind="mergesort"
        ).reset_index(drop=True)
        
        df_pos_stats = df_pos_stats_full.drop(columns=["raw_hits", "orig_pos_num"])
        
        st.dataframe(
            df_pos_stats,
            column_config={
                "Pozycja": st.column_config.TextColumn("Pozycja", width="small"),
                "Trafienia T+1": st.column_config.TextColumn("Trafienia T+1", width="small"),
                "Ostatnia": st.column_config.NumberColumn("Ostatnia", width="small"),
                "Najczęstsza": st.column_config.TextColumn("Najczęstsza", width="small"),
                "Średnia": st.column_config.NumberColumn("Średnia", format="%.1f", width="small")
            },
            hide_index=True,
            use_container_width=True,
            height=600,
            key=f"pos_stats_tbl_{section_id}"
        )

    # -----------------------------------------------------------------
    # POZIOM 2: DRUGA TABELA (NIEBIESKA 🟦) — ZACHOWYWANIE POZYCJI
    # -----------------------------------------------------------------
    st.divider()
    st.subheader("🟦 2. Tabela Niebieska: Śledzenie pozycji bez przemieszania")
    
    col_opt1, col_opt2 = st.columns([1.8, 1])
    with col_opt1:
        stabilization_mode = st.radio(
            "Wybierz sposób utrzymania pozycji w Tabeli Niebieskiej:",
            options=[
                "Tryb B (Stos liderów): Nowy lider wchodzi na pozycję, poprzedni zostaje pod nim (z etykietą P..)",
                "Tryb A (Stałe kolumny): Pozycje zakotwiczone na starcie zostają w swojej kolumnie do końca"
            ],
            index=0,
            key=f"stab_mode_{section_id}"
        )
    with col_opt2:
        blue_steps = st.radio(
            "Liczba losowań w Tabeli Niebieskiej:",
            options=[15, 20, 25, 30],
            index=0,
            horizontal=True,
            key=f"blue_steps_{section_id}"
        )

    rolling_window = int(selected_window)
    all_sets = df["numbers_set"].tolist()
    all_lists = df["numbers_list"].tolist()
    all_ids = df["draw_id"].tolist()
    all_times = df["draw_time"].tolist()
    total_df_rows = len(df)

    start_idx_blue = max(rolling_window - 1, total_df_rows - 1 - blue_steps)

    # Funkcja pomocnicza wyliczająca ranking 1..20 w dowolnym punkcie t
    def get_ranking_at_step(t_idx):
        if t_idx == total_df_rows - 1:
            return [
                {
                    "orig_pos": int(r_row["orig_pos_num"]),
                    "raw_hits": int(r_row["raw_hits"]),
                    "ball": int(r_row["Ostatnia"])
                }
                for _, r_row in df_pos_stats_full.iterrows()
            ]
        win_start = t_idx - rolling_window + 1
        win_end = t_idx + 1
        win_sets = all_sets[win_start:win_end]
        win_lists = all_lists[win_start:win_end]
        total_trans = len(win_sets) - 1
        nums_t = all_lists[t_idx]
        
        pos_temp = []
        for i in range(1, 21):
            p_idx = i - 1
            repeat_t1_count = sum(1 for k in range(total_trans) if win_lists[k][p_idx] in win_sets[k + 1])
            pos_temp.append({
                "orig_pos": i,
                "raw_hits": repeat_t1_count,
                "ball": nums_t[p_idx]
            })
        df_step = pd.DataFrame(pos_temp).sort_values(by="raw_hits", ascending=False, kind="mergesort").reset_index(drop=True)
        return df_step.to_dict("records")

    # Jeśli wybrano Tryb A: ustalamy kolejność pozycji raz w punkcie startowym (start_idx_blue)
    anchored_order = [item["orig_pos"] for item in get_ranking_at_step(start_idx_blue)]

    rolling_rows_html = []
    col_blue_hits = {r: 0 for r in range(1, 21)}
    orig_pos_blue_hits = {p: 0 for p in range(1, 21)}
    orig_pos_appearances = {p: 0 for p in range(1, 21)}
    latest_col_data = {}
    evaluated_draws_count = 0

    is_mode_b = stabilization_mode.startswith("Tryb B")

    if is_mode_b:
        headers_rolling_html = "".join([
            f"<th style='padding: 6px 2px; text-align: center; color: #4da6ff; font-size: 11px; width: 42px; border-right: 1px solid #2a2e39;'>M.{col_i}</th>" 
            for col_i in range(1, 21)
        ])
    else:
        headers_rolling_html = "".join([
            f"<th title='Zakotwiczona oryginalna Poz. {anchored_order[col_i-1]:02d}' style='padding: 6px 2px; text-align: center; color: #4da6ff; font-size: 11px; width: 38px; border-right: 1px solid #2a2e39;'>"
            f"{col_i}<br><span style='font-size:9px; color:#8a94a6;'>(P{anchored_order[col_i-1]:02d})</span></th>" 
            for col_i in range(1, 21)
        ])

    for t in range(total_df_rows - 1, start_idx_blue - 1, -1):
        is_latest_unverified = (t == total_df_rows - 1)
        next_draw_set = all_sets[t + 1] if not is_latest_unverified else set()
        nums_t = all_lists[t]

        if not is_latest_unverified:
            evaluated_draws_count += 1

        if is_mode_b:
            # TRYB B: W każdym wierszu na pozycję 1..20 wchodzi aktualny lider tego miejsca,
            # a poprzedni lider zostaje w wierszu pod nim (widać jego numer P.. i czy trafił w T+1)
            step_ranking = get_ranking_at_step(t)
        else:
            # TRYB A: Kolumny 1..20 trzymają na stałe pozycje ustalone na starcie testu
            step_ranking = [
                {
                    "orig_pos": orig_p,
                    "raw_hits": 0,
                    "ball": nums_t[orig_p - 1]
                }
                for orig_p in anchored_order
            ]

        row_blue_count = 0
        cells_html = []

        for rank_idx, item in enumerate(step_ranking):
            col_nr = rank_idx + 1
            ball_val = int(item["ball"])
            orig_pos = int(item["orig_pos"])
            pos_tag = f"<span style='font-size:8px; color:#7c8698; display:block; line-height:9px;'>P{orig_pos:02d}</span>" if is_mode_b else ""

            if is_latest_unverified:
                latest_col_data[col_nr] = {"ball": ball_val, "orig_pos": orig_pos}
                cell_content = (
                    f"<div style='display:flex; flex-direction:column; align-items:center;'>"
                    f"<span style='color:#ffd166; font-weight:bold; font-size:11px;'>{ball_val:02d}</span>"
                    f"{pos_tag}</div>"
                )
            else:
                orig_pos_appearances[orig_pos] += 1
                is_hit = (ball_val in next_draw_set)
                if is_hit:
                    col_blue_hits[col_nr] += 1
                    orig_pos_blue_hits[orig_pos] += 1
                    row_blue_count += 1
                    cell_content = (
                        f"<div title='Miejsce {col_nr} | Oryg. Poz. {orig_pos:02d} | Liczba {ball_val:02d} TRAFIONA w #{all_ids[t+1]}' "
                        f"style='display:inline-flex; flex-direction:column; align-items:center; justify-content:center; "
                        f"width:34px; height:28px; border:2px solid #00aaff; border-radius:4px; "
                        f"background-color:rgba(0, 170, 255, 0.35); color:#ffffff; font-weight:bold; "
                        f"font-size:11px; margin:1px; box-sizing:border-box; box-shadow: 0 0 5px rgba(0,170,255,0.6);'>"
                        f"<span style='line-height:11px;'>{ball_val:02d}</span>"
                        f"{pos_tag}</div>"
                    )
                else:
                    cell_content = (
                        f"<div title='Miejsce {col_nr} | Oryg. Poz. {orig_pos:02d}' "
                        f"style='display:flex; flex-direction:column; align-items:center;'>"
                        f"<span style='color:#a8b0c0; font-size:11px;'>{ball_val:02d}</span>"
                        f"{pos_tag}</div>"
                    )

            cells_html.append(f"<td style='padding: 3px 1px; text-align: center; border-right: 1px solid #232731;'>{cell_content}</td>")

        d_id = all_ids[t]
        d_time = all_times[t]

        if is_latest_unverified:
            sum_cell_html = "<td style='padding: 4px 6px; text-align: center; font-weight: bold; font-size: 11px; color: #ffd166; border-left: 2px solid #333945;'>⏳ W grze</td>"
        else:
            badge_color = "#00aaff" if row_blue_count > 0 else "#6c7385"
            badge_bg = "rgba(0, 170, 255, 0.18)" if row_blue_count > 0 else "transparent"
            sum_cell_html = f"<td style='padding: 4px 6px; text-align: center; font-weight: bold; font-size: 12px; color: {badge_color}; background-color: {badge_bg}; border-left: 2px solid #333945;'>{row_blue_count}</td>"

        row_html = f"""
        <tr style='border-bottom: 1px solid #262a34;'>
            <td style='padding: 6px 6px; font-weight: bold; color: #ffffff; white-space: nowrap; font-size: 11px;'>{d_id}</td>
            <td style='padding: 6px 6px; color: #9da3af; white-space: nowrap; font-size: 11px;'>{d_time}</td>
            {''.join(cells_html)}
            {sum_cell_html}
        </tr>
        """
        rolling_rows_html.append(row_html)

    col_roll_tab, col_roll_pos = st.columns([1.6, 0.9], gap="large")
    
    with col_roll_tab:
        if is_mode_b:
            st.markdown(f"#### 📋 2. Tabela Losowań 🟦 — Stos Liderów (ostatnie {blue_steps} losowań)")
            st.caption("Gdy w nowym losowaniu inna pozycja ma najwięcej trafień, wskakuje na górę (np. na `M.1`), a poprzednia **zostaje dokładnie w wierszu pod nią** wraz z podpisem `P..` (np. `P10`, wyżej `P15`) i jest sprawdzana na kolejne losowanie.")
        else:
            st.markdown(f"#### 📋 2. Tabela Losowań 🟦 — Stałe Zakotwiczone Pozycje (ostatnie {blue_steps} losowań)")
            st.caption("Pozycje wyłonione na początku badanego okresu **zostają w swoich kolumnach do samego końca**, bez przeskakiwania między miejscami.")

        rolling_full_html = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <style>
                body {{ margin: 0; padding: 0; background-color: #0e1117; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
                .table-container {{ max-height: 600px; overflow-y: auto; overflow-x: auto; border: 1px solid #333945; border-radius: 8px; }}
                table {{ width: 100%; border-collapse: collapse; }}
                thead {{ position: sticky; top: 0; background-color: #161922; z-index: 10; border-bottom: 2px solid #333945; }}
                th {{ padding: 6px 4px; text-align: left; color: #e6e6e6; font-size: 11px; }}
            </style>
        </head>
        <body>
            <div class="table-container">
                <table>
                    <thead>
                        <tr>
                            <th style="width: 70px;">Nr</th>
                            <th style="width: 50px;">Czas</th>
                            {headers_rolling_html}
                            <th style="width: 55px; text-align: center; color: #00aaff;">🟦 Suma</th>
                        </tr>
                    </thead>
                    <tbody>
                        {''.join(rolling_rows_html)}
                    </tbody>
                </table>
            </div>
        </body>
        </html>
        """
        components.html(rolling_full_html, height=620, scrolling=False)

    with col_roll_pos:
        st.markdown(f"#### 📊 2. Tabela Pozycji Trafień 🟦 (z {blue_steps} losowań)")
        st.caption("Zestawienie trafień dla poszczególnych miejsc (1–20) z pokazaniem, która pozycja zajmuje dane miejsce teraz oraz ile ma trafień.")
        
        pos_summary_rows = []
        for r in range(1, 21):
            b_hits = col_blue_hits[r]
            eff_pct = (b_hits / evaluated_draws_count * 100.0) if evaluated_draws_count > 0 else 0.0
            curr_info = latest_col_data.get(r, {"ball": 0, "orig_pos": r})
            curr_ball = curr_info["ball"]
            orig_p = curr_info["orig_pos"]
            
            # Ile razy sama oryginalna pozycja (np. Poz. 10) trafiła w całym okresie 15 losowań (nawet gdy spadła niżej)
            orig_total_hits = orig_pos_blue_hits[orig_p]
            
            pos_summary_rows.append({
                "Miejsce": f"Miejsce {r:02d}",
                "raw_blue": b_hits,
                "🟦 Trafienia miejsca": f"{b_hits} ({eff_pct:.1f}%)",
                "Aktualna Poz.": f"Poz. {orig_p:02d}",
                "Trafienia tej Poz.": f"{orig_total_hits}/{evaluated_draws_count}",
                "Teraz w grze": int(curr_ball)
            })
            
        df_roll_pos = pd.DataFrame(pos_summary_rows).sort_values(
            by="raw_blue", ascending=False, kind="mergesort"
        ).drop(columns=["raw_blue"])
        
        st.dataframe(
            df_roll_pos,
            column_config={
                "Miejsce": st.column_config.TextColumn("Miejsce (1-20)", width="small"),
                "🟦 Trafienia miejsca": st.column_config.TextColumn("🟦 Trafienia kolumny", width="small"),
                "Aktualna Poz.": st.column_config.TextColumn("Jaka pozycja teraz", width="small"),
                "Trafienia tej Poz.": st.column_config.TextColumn("Stałe traf. pozycji", width="small"),
                "Teraz w grze": st.column_config.NumberColumn("W grze", width="small"),
            },
            hide_index=True,
            use_container_width=True,
            height=620,
            key=f"roll_pos_tbl_{section_id}"
        )


# =====================================================================
# WYWOŁANIE GŁÓWNEJ SEKCJI (Domyślnie 20 dla Tabeli 1, 15 dla Niebieskiej)
# =====================================================================
render_keno_section(section_id=1, default_top_val=20)










# =====================================================================
# MODUŁ V40.2 MOBILE (PEŁNY UKŁAD PIONOWY + ODŚWIEŻANIE + WSPÓLNY SILNIK O.7)
# Zastąp tym kodem wszystko od początku modułu V40 aż do samego końca app.py.
# =====================================================================
import math
from collections import defaultdict, Counter
from itertools import combinations
from datetime import datetime, timedelta
try:
    from zoneinfo import ZoneInfo
except Exception:
    ZoneInfo = None


# =====================================================================
# WSPÓLNY SILNIK V40 (UŻYWANY JEDNOCZEŚNIE PRZEZ DECYZJĘ I ARENĘ)
# =====================================================================
def _get_zone(pos_nr):
    if pos_nr <= 7:
        return 0
    elif pos_nr <= 14:
        return 1
    return 2


def _zone_badge(z_idx):
    return "🔵 Niska" if z_idx == 0 else ("🟡 Środek" if z_idx == 1 else "🟠 Wysoka")


def _apply_selection_v40(sorted_cands, pair_mode="mixed_div"):
    if pair_mode == "raw" or len(sorted_cands) < 5:
        return [dict(item, Rank=f"#{i + 1}") for i, item in enumerate(sorted_cands)]

    selected = []
    used_idx = set()
    zone_cnt = [0, 0, 0]
    red_cnt = 0

    def pick_first(pred_fn):
        for idx, c in enumerate(sorted_cands):
            if idx not in used_idx and pred_fn(c):
                return idx
        return None

    if pair_mode == "fresh_pair":
        idx1 = pick_first(lambda c: not c["in_p1"])
        if idx1 is None:
            idx1 = 0
        c1 = sorted_cands[idx1]
        selected.append(c1); used_idx.add(idx1); zone_cnt[c1["zone"]] += 1
        if c1["in_p1"]:
            red_cnt += 1

        idx2 = pick_first(lambda c: (not c["in_p1"]) and c["zone"] != c1["zone"])
        if idx2 is None:
            idx2 = pick_first(lambda c: not c["in_p1"])
        if idx2 is None:
            idx2 = pick_first(lambda c: True)
        c2 = sorted_cands[idx2]
        selected.append(c2); used_idx.add(idx2); zone_cnt[c2["zone"]] += 1
        if c2["in_p1"]:
            red_cnt += 1
        max_reds_top5 = 1
    else:
        idx1 = 0
        c1 = sorted_cands[idx1]
        selected.append(c1); used_idx.add(idx1); zone_cnt[c1["zone"]] += 1
        if c1["in_p1"]:
            red_cnt += 1

        idx2 = pick_first(lambda c: c["zone"] != c1["zone"] and (red_cnt == 0 or not c["in_p1"]))
        if idx2 is None:
            idx2 = pick_first(lambda c: red_cnt == 0 or not c["in_p1"])
        if idx2 is None:
            idx2 = pick_first(lambda c: c["zone"] != c1["zone"])
        if idx2 is None:
            idx2 = pick_first(lambda c: True)
        c2 = sorted_cands[idx2]
        selected.append(c2); used_idx.add(idx2); zone_cnt[c2["zone"]] += 1
        if c2["in_p1"]:
            red_cnt += 1
        max_reds_top5 = 2

    missing_z = [z for z in (0, 1, 2) if zone_cnt[z] == 0]
    best_rem_sc = max(c["Score"] for i, c in enumerate(sorted_cands) if i not in used_idx)
    idx3 = None
    if missing_z:
        mz = missing_z[0]
        idx3 = pick_first(
            lambda c: c["zone"] == mz
            and (red_cnt < max_reds_top5 or not c["in_p1"] or c["is_super_leader"])
            and c["Score"] >= best_rem_sc - 10.0
        )
    if idx3 is None:
        idx3 = pick_first(lambda c: zone_cnt[c["zone"]] < 2 and (red_cnt < max_reds_top5 or not c["in_p1"] or c["is_super_leader"]))
    if idx3 is None:
        idx3 = pick_first(lambda c: True)
    c3 = sorted_cands[idx3]
    selected.append(c3); used_idx.add(idx3); zone_cnt[c3["zone"]] += 1
    if c3["in_p1"]:
        red_cnt += 1

    while len(selected) < 5:
        idx_n = pick_first(lambda c: zone_cnt[c["zone"]] < 2 and (red_cnt < max_reds_top5 or not c["in_p1"] or c["is_super_leader"]))
        if idx_n is None:
            idx_n = pick_first(lambda c: zone_cnt[c["zone"]] < 2)
        if idx_n is None:
            idx_n = pick_first(lambda c: True)
        cn = sorted_cands[idx_n]
        selected.append(cn); used_idx.add(idx_n); zone_cnt[cn["zone"]] += 1
        if cn["in_p1"]:
            red_cnt += 1

    for idx, c in enumerate(sorted_cands):
        if idx not in used_idx:
            selected.append(c)

    return [dict(item, Rank=f"#{i + 1}") for i, item in enumerate(selected)]


def build_v40_scorer(all_lists, all_sets, w_size, earliest_eval_idx, engine_mode="hybrid", pair_mode="mixed_div"):
    total_draws = len(all_lists)
    blue_eval_len = max(w_size, 12)
    earliest_needed = max(max(w_size, 15) - 1, earliest_eval_idx - max(w_size, 15) - 16)
    min_mode_thr = 3 if w_size >= 12 else 2
    use_blue = (engine_mode == "hybrid")
    node_scale = 0.88 if w_size <= 6 else (0.95 if w_size <= 8 else (0.78 if w_size <= 10 else 0.62))
    base_scale = 0.96 if w_size <= 6 else (1.00 if w_size <= 8 else (1.08 if w_size <= 10 else 1.18))
    local_meta = {}

    for t_i in range(earliest_needed, total_draws):
        w_lists = all_lists[t_i - w_size + 1 : t_i + 1]
        w_sets = all_sets[t_i - w_size + 1 : t_i + 1]
        n_trans = max(1, len(w_lists) - 1)
        curr_l = all_lists[t_i]
        next_s = all_sets[t_i + 1] if (t_i + 1 < total_draws) else set()

        w15_lists = all_lists[max(0, t_i - 14) : t_i + 1]
        w15_sets = all_sets[max(0, t_i - 14) : t_i + 1]
        n15_trans = max(1, len(w15_lists) - 1)

        white_hits_w = [0] * 21
        white_hits_15 = [0] * 21
        pos_modes = {}
        all_modes_set = set()
        pos_rank_tmp = []

        for i in range(1, 21):
            p_idx = i - 1
            rw = sum(1 for k in range(n_trans) if w_lists[k][p_idx] in w_sets[k + 1])
            white_hits_w[i] = rw
            white_hits_15[i] = sum(1 for k in range(n15_trans) if w15_lists[k][p_idx] in w15_sets[k + 1])

            cnts = Counter(w_lists[k][p_idx] for k in range(len(w_lists)))
            m_cnt = max(cnts.values())
            m_val = min(k for k, v in cnts.items() if v == m_cnt)
            pos_modes[i] = (m_val, m_cnt)
            if m_cnt >= min_mode_thr:
                all_modes_set.add(m_val)

            if use_blue:
                pos_rank_tmp.append((rw, i, curr_l[p_idx]))

        blue_col_for_pos = {}
        blue_hit_by_col = {}
        if use_blue:
            pos_rank_tmp.sort(key=lambda x: (-x[0], x[1]))
            for r_idx, (_, o_pos, b_val) in enumerate(pos_rank_tmp):
                m_col = r_idx + 1
                blue_col_for_pos[o_pos] = m_col
                blue_hit_by_col[m_col] = (b_val in next_s) if (t_i + 1 < total_draws) else False

        local_meta[t_i] = {
            "white_hits_w": white_hits_w,
            "white_hits_15": white_hits_15,
            "n15_trans": n15_trans,
            "pos_modes": pos_modes,
            "all_modes_set": all_modes_set,
            "blue_col_for_pos": blue_col_for_pos,
            "blue_hit_by_col": blue_hit_by_col,
        }

    score_cache = {}

    def score_at_t(t_idx, return_df=False):
        if t_idx in score_cache and not return_df:
            return score_cache[t_idx]

        w_lists = all_lists[t_idx - w_size + 1 : t_idx + 1]
        w_sets = all_sets[t_idx - w_size + 1 : t_idx + 1]
        trans_count = max(1, len(w_lists) - 1)
        curr_nums = all_lists[t_idx]

        prev1_set = all_sets[t_idx - 1] if t_idx >= 1 else set()
        prev2_set = all_sets[t_idx - 2] if t_idx >= 2 else set()
        prev3_set = all_sets[t_idx - 3] if t_idx >= 3 else set()

        meta_now = local_meta[t_idx]
        white_w_now = meta_now["white_hits_w"]
        white_15_now = meta_now["white_hits_15"]
        n15_trans_now = meta_now["n15_trans"]
        pos_modes_now = meta_now["pos_modes"]
        all_modes_set_now = meta_now["all_modes_set"]
        blue_col_map = meta_now["blue_col_for_pos"]
        max_w_curr = max(white_w_now[1:]) if total_draws > 1 else 3
        max_w15 = max(white_15_now[1:]) if total_draws > 1 else 5

        sq1 = [False] * 21
        sq2 = [False] * 21
        sq3 = [False] * 21
        if t_idx >= 1:
            s0, l1 = all_sets[t_idx], all_lists[t_idx - 1]
            for p in range(20):
                if l1[p] in s0:
                    sq1[p + 1] = True
        if t_idx >= 2:
            s1, l2 = all_sets[t_idx - 1], all_lists[t_idx - 2]
            for p in range(20):
                if l2[p] in s1:
                    sq2[p + 1] = True
        if t_idx >= 3:
            s2, l3 = all_sets[t_idx - 2], all_lists[t_idx - 3]
            for p in range(20):
                if l3[p] in s2:
                    sq3[p + 1] = True

        blue_hits = [0] * 21
        blue_r2 = [0] * 21
        blue_steps = 0
        prev1_blue = {}
        prev2_blue = {}
        if use_blue:
            start_b = max(earliest_needed, t_idx - blue_eval_len)
            for b_t in range(start_b, t_idx):
                blue_steps += 1
                bmap = local_meta[b_t]["blue_hit_by_col"]
                is_r2 = (b_t >= t_idx - 2)
                for mc in range(1, 21):
                    if bmap.get(mc, False):
                        blue_hits[mc] += 1
                        if is_r2:
                            blue_r2[mc] += 1
            prev1_blue = local_meta[t_idx - 1]["blue_hit_by_col"] if (t_idx - 1) in local_meta else {}
            prev2_blue = local_meta[t_idx - 2]["blue_hit_by_col"] if (t_idx - 2) in local_meta else {}

        win_ball_freq = [0] * 71
        win_ball_t1_all = [0] * 71
        win_ball_t1_past = [0] * 71
        for k_i, d_l in enumerate(w_lists):
            nxt_ws = w_sets[k_i + 1] if k_i < trans_count else None
            is_past_trans = (k_i < trans_count - 1)
            for b in d_l:
                win_ball_freq[b] += 1
                if nxt_ws is not None and b in nxt_ws:
                    win_ball_t1_all[b] += 1
                    if is_past_trans:
                        win_ball_t1_past[b] += 1

        denom_b = max(1, blue_steps)
        raw_candidates = []

        for p_i in range(20):
            pos_nr = p_i + 1
            ball = curr_nums[p_i]
            z_id = _get_zone(pos_nr)

            pw_hits = white_w_now[pos_nr]
            pw_rate = pw_hits / trans_count
            pw_rel = pw_hits / max(1.0, float(max_w_curr))
            w15_h = white_15_now[pos_nr]
            w15_ratio = w15_h / max(1.0, float(max_w15))

            s_d1, s_d2, s_d3 = sq1[pos_nr], sq2[pos_nr], sq3[pos_nr]
            o_r3 = (1 if s_d1 else 0) + (1 if s_d2 else 0) + (1 if s_d3 else 0)
            s_adj = (pos_nr > 1 and sq1[pos_nr - 1]) or (pos_nr < 20 and sq1[pos_nr + 1])

            bf_win = win_ball_freq[ball]
            bf_rate = bf_win / max(1, w_size)
            bt1_all = win_ball_t1_all[ball]
            bt1_past = win_ball_t1_past[ball]

            in_p1 = (ball in prev1_set)
            in_p2 = (ball in prev2_set)
            in_p3 = (ball in prev3_set)
            streak_len = 1 + (1 if in_p1 else 0) + (1 if (in_p1 and in_p2) else 0) + (1 if (in_p1 and in_p2 and in_p3) else 0)

            mode_ball, mode_cnt = pos_modes_now[pos_nr]
            is_exact_mode = (ball == mode_ball and mode_cnt >= min_mode_thr)
            in_modes = (ball in all_modes_set_now)

            m_col = blue_col_map.get(pos_nr, 0) if use_blue else 0
            b_cnt = blue_hits[m_col] if use_blue else 0
            b_rate = (b_cnt / denom_b) if use_blue else 0.0
            b_u1 = prev1_blue.get(m_col, False) if use_blue else False
            b_u2 = prev2_blue.get(m_col, False) if use_blue else False

            is_super_leader = (
                (use_blue and m_col == 1 and b_rate >= 0.45)
                or ((not in_p1) and bt1_past >= 2 and (in_modes or is_exact_mode))
            )

            if 0.33 <= pw_rate <= 0.65:
                pts_own_w = 22.0 + (pw_rel * 8.0)
            elif pw_rate > 0.65:
                pts_own_w = 23.0 + (pw_rel * 3.0)
            else:
                pts_own_w = (pw_rate / 0.33) * 19.0 + (pw_rel * 3.0)

            pts_w15_anchor = w15_ratio * (11.0 if w_size >= 10 else 9.0)
            pillar_pos = (pts_own_w * base_scale) + pts_w15_anchor

            if use_blue:
                if s_d1 and b_u1:
                    pts_node = 15.5
                elif s_d1:
                    pts_node = 13.5
                elif b_u1:
                    pts_node = 11.5
                elif s_d2 and b_u2:
                    pts_node = 9.5
                elif s_d2 or b_u2:
                    pts_node = 6.5
                elif s_adj:
                    pts_node = 3.0
                else:
                    pts_node = 0.0

                pts_blue = min(18.0, (b_rate / 0.50) * 15.5 + (2.5 if (m_col <= 6 and b_rate >= 0.30) else 0.0))
                pillar_node = max(0.0, (pts_node * node_scale) + pts_blue - (3.5 if (s_d1 and s_d2 and s_d3) else 0.0))
            else:
                if s_d1 and s_d2 and s_d3:
                    pts_node = 13.5
                elif s_d1 and s_d2:
                    pts_node = 18.0
                elif s_d1:
                    pts_node = 17.0
                elif s_d2:
                    pts_node = 11.5
                elif s_d3:
                    pts_node = 7.5
                elif s_adj:
                    pts_node = 4.0
                else:
                    pts_node = 0.0
                pillar_node = (pts_node * node_scale) + min(8.0, o_r3 * 2.6)

            is_overheated = (bf_rate >= 0.80)
            is_long_streak = (streak_len >= 4)
            is_hot_wave = (0.67 < bf_rate < 0.80)
            is_golden_wave = (0.28 <= bf_rate <= 0.67) and (bt1_past >= 1 or bf_win >= 2)

            if is_overheated:
                pts_wave = -5.5; wave_tag = f"🌡️ {bf_win}/{w_size}"
            elif is_long_streak:
                pts_wave = 8.5 if is_super_leader else 6.0
                wave_tag = f"🔥4x ({bf_win}/{w_size})"
            elif is_hot_wave and not in_p1:
                pts_wave = 16.5; wave_tag = f"🔥 {bf_win}/{w_size}"
            elif is_hot_wave and in_p1:
                pts_wave = 10.5; wave_tag = f"🔥 {bf_win}/{w_size}"
            elif is_golden_wave and not in_p1:
                pts_wave = 16.0; wave_tag = f"🎯 {bf_win}/{w_size}"
            elif is_golden_wave and in_p1:
                pts_wave = 13.0; wave_tag = f"🎯 {bf_win}/{w_size}"
            elif not in_p1 and (s_d1 or pw_rate >= 0.40):
                pts_wave = 13.5; wave_tag = "Mocna Poz."
            elif in_p1 and (s_d1 or pw_rate >= 0.40):
                pts_wave = 10.5; wave_tag = "Mocna Poz."
            elif 0.20 <= bf_rate <= 0.67:
                pts_wave = 9.5 if not in_p1 else 7.5
                wave_tag = f"⚖️ {bf_win}/{w_size}"
            else:
                pts_wave = 6.0; wave_tag = f"🌱 {bf_win}/{w_size}"

            pts_rep = min(9.5, bt1_past * 3.5 + (1.0 if (in_p1 and bt1_past >= 1) else 0.0))
            pts_mode = 3.5 if is_exact_mode else (2.0 if in_modes else 0.0)
            pillar_ball = pts_wave + pts_rep + pts_mode

            cold_adj = 0.0
            if not is_super_leader:
                if o_r3 == 0 and (not use_blue or blue_r2[m_col] == 0):
                    cold_adj -= 6.5
                if w15_h <= 1 and n15_trans_now >= 12 and not s_d1:
                    cold_adj -= 5.0

            raw_total = (pillar_pos * (0.82 if use_blue else 0.90)) + pillar_node + pillar_ball + cold_adj
            final_score = round(min(98.0, max(5.0, raw_total)), 1)

            if is_super_leader:
                verdict_str = "🛡️ Super-Lider"
            elif is_overheated:
                verdict_str = "🌡️ Przegrzana"
            elif is_golden_wave and (s_d1 or (use_blue and b_u1)):
                verdict_str = "💎 Złota+Kw."
            elif use_blue and b_rate >= 0.40:
                verdict_str = f"🟦 M.{m_col:02d} ({b_cnt}/{blue_steps})"
            elif s_d1:
                verdict_str = f"⬜ Kw. P{pos_nr:02d}"
            elif cold_adj <= -6.5:
                verdict_str = "❄️ Uśpiona"
            else:
                verdict_str = wave_tag

            pos_label = f"P{pos_nr:02d}" if not use_blue else f"P{pos_nr:02d}|M.{m_col:02d}"
            kula_badge = f"{'🔴' if in_p1 else '🟢'} {ball:02d}"
            raw_candidates.append({
                "pos_nr": pos_nr, "zone": z_id, "in_p1": in_p1, "blue_m": m_col,
                "w15_hits": w15_h, "pw_pct": round(pw_rate * 100.0, 1), "b_pct": round(b_rate * 100.0, 1),
                "is_overheated": 1 if is_overheated else 0, "bt1_past": bt1_past,
                "is_super_leader": is_super_leader,
                "Kula": ball, "Kula_lbl": kula_badge, "Poz.": pos_label,
                "Strefa": _zone_badge(z_id),
                "Typ": "🔴 T-1" if in_p1 else "🟢 Świeża",
                "Score": final_score, "Status": verdict_str,
            })

        raw_candidates.sort(key=lambda x: (-x["Score"], x["is_overheated"], x["in_p1"], -x["pw_pct"], -x["b_pct"]))
        raw_top2_balls = (int(raw_candidates[0]["Kula"]), int(raw_candidates[1]["Kula"]))
        final_cands = _apply_selection_v40(raw_candidates, pair_mode=pair_mode)

        res = (final_cands, raw_top2_balls, win_ball_freq, win_ball_t1_all, all_modes_set_now)
        score_cache[t_idx] = res

        if return_df:
            df_c = pd.DataFrame(final_cands)
            cols = ["Rank"] + [c for c in df_c.columns if c != "Rank"]
            return df_c[cols], win_ball_freq, win_ball_t1_all, all_modes_set_now
        return res

    return score_at_t


def _analyze_gaps(flags):
    n = len(flags)
    hit_indices = [i for i, f in enumerate(flags) if f]
    max_gap = cur_gap = 0
    for f in flags:
        if not f:
            cur_gap += 1
            if cur_gap > max_gap:
                max_gap = cur_gap
        else:
            cur_gap = 0
    if len(hit_indices) >= 2:
        gaps_between = [hit_indices[j] - hit_indices[j - 1] - 1 for j in range(1, len(hit_indices))]
        avg_gap = sum(gaps_between) / len(gaps_between)
        avg_cycle = n / len(hit_indices)
        curr_gap = (n - 1) - hit_indices[-1]
    elif len(hit_indices) == 1:
        avg_gap = float(max_gap)
        avg_cycle = float(n)
        curr_gap = (n - 1) - hit_indices[0]
    else:
        avg_gap = float(n)
        avg_cycle = float(n)
        curr_gap = n
    return {
        "hits": len(hit_indices), "avg_gap": avg_gap, "avg_cycle": avg_cycle,
        "max_gap": max_gap, "curr_gap": curr_gap,
    }


def _check_draw_freshness(last_time_str):
    try:
        t_last = datetime.strptime(last_time_str[-5:], "%H:%M")
        t_target = t_last + timedelta(minutes=4)
        target_str = t_target.strftime("%H:%M")
    except Exception:
        return "T+1", None, None

    try:
        now_pl = datetime.now(ZoneInfo("Europe/Warsaw")) if ZoneInfo is not None else datetime.now()
        target_dt = now_pl.replace(hour=t_target.hour, minute=t_target.minute, second=0, microsecond=0)
        diff_sec = (now_pl - target_dt).total_seconds()
        if diff_sec < -12 * 3600:
            target_dt -= timedelta(days=1)
        elif diff_sec > 12 * 3600:
            target_dt += timedelta(days=1)
        delay_min = (now_pl - target_dt).total_seconds() / 60.0
        return target_str, delay_min, now_pl.strftime("%H:%M")
    except Exception:
        return target_str, None, None


# =====================================================================
# ZAKŁADKA 1: DECYZJA V40.2 (DOMYŚLNIE STAŁE OKNO 7, PEŁNY PION)
# =====================================================================
def render_prediction_algorithm(df_full, shared_o7_live, shared_warmup):
    all_windows = [5, 6, 7, 8, 9, 10, 12, 15]
    core_windows = [5, 6, 7, 8, 9]
    short_windows = [5, 6, 7, 8]
    eval_long = 30
    eval_short = 10
    max_table_bt = 40

    all_lists = df_full["numbers_list"].tolist()
    all_sets = df_full["numbers_set"].tolist()
    all_ids = df_full["draw_id"].tolist()
    all_times = df_full["draw_time"].tolist()
    total_draws = len(df_full)
    latest_idx = total_draws - 1

    last_draw_id = int(all_ids[latest_idx])
    target_draw_id = last_draw_id + 1
    last_time_str = str(all_times[latest_idx]).strip()
    target_time_str, _, _ = _check_draw_freshness(last_time_str)

    mode_map = {
        "🔄 Hybryda (Tabela 1 + Niebieska 🟦)": "hybrid",
        "⬜ Bez Tabeli Niebieskiej": "no_blue",
    }
    pair_filter_map = {
        "🛡️ Mieszana (2 strefy, max 1 🔴)": "mixed_div",
        "📋 Surowy Ranking": "raw",
        "🟢 Czyste Świeże (#1+#2 bez 🔴)": "fresh_pair",
    }
    leader_mode_map = {
        "📌 Stałe Okno 7 (Domyślne)": "pin_7",
        "📌 Stałe Okno 9": "pin_9",
        "🎯 Auto (5–9)": "auto_5_9",
        "🎯 Auto (5–8)": "auto_5_8",
    }

    with st.expander("⚙️ Ustawienia silnika (domyślnie: Hybryda | Mieszana | Stałe Okno 7)", expanded=False):
        selected_mode_label = st.radio(
            "🎛️ Tryb silnika:", options=list(mode_map.keys()),
            index=0, horizontal=True, key="v402_engine_mode"
        )
        selected_pf_label = st.radio(
            "🎯 Filtr rankingu:", options=list(pair_filter_map.keys()),
            index=0, horizontal=True, key="v402_pair_filter"
        )
        selected_leader_label = st.radio(
            "🏆 Wybór okna:", options=list(leader_mode_map.keys()),
            index=0, horizontal=True, key="v402_leader_mode"
        )

    active_mode = mode_map[selected_mode_label]
    active_pf = pair_filter_map[selected_pf_label]
    leader_mode = leader_mode_map[selected_leader_label]
    is_no_blue = (active_mode == "no_blue")
    pf_short = "🛡️ MIESZANA" if active_pf == "mixed_div" else ("📋 SUROWY" if active_pf == "raw" else "🟢 ŚWIEŻA")
    mode_tag = ("⬜ BEZ NIEB." if is_no_blue else "🔄 HYBRYDA") + f" | {pf_short}"

    curr_cfg_sig = f"{active_mode}|{active_pf}"
    if st.session_state.get("v402_last_sig") != curr_cfg_sig:
        for k_del in ["v402_sim_msg", "v402_sim_df"]:
            st.session_state.pop(k_del, None)
        st.session_state["v402_last_sig"] = curr_cfg_sig

    def calc_top3_power(t3_chron, ph_chron):
        n_w = max(1, len(t3_chron))
        hits_2p_30 = sum(1 for x in t3_chron if x >= 2)
        hits_3z3_30 = sum(1 for x in t3_chron if x == 3)
        ball3_pct = (sum(t3_chron) / (n_w * 3.0)) * 100.0
        p_both_30 = sum(1 for x in ph_chron if x == 2)
        rec10_2p = sum(1 for x in t3_chron[-eval_short:] if x >= 2)
        rec5_any = sum(1 for x in t3_chron[-5:] if x >= 1)
        return (
            (ball3_pct * 2.2)
            + ((hits_2p_30 / n_w) * 48.0)
            + (hits_3z3_30 * 4.5)
            + (p_both_30 * 2.5)
            + (rec10_2p * 1.6)
            + (rec5_any * 0.6)
        )

    live_earliest = max(35, latest_idx - max_table_bt - 2)
    win_scorers = {}
    win_summary = {}
    consensus_cnt = defaultdict(int)

    for w_val in all_windows:
        if w_val == 7 and active_mode == "hybrid" and active_pf == "mixed_div" and shared_o7_live is not None:
            sc = shared_o7_live
        else:
            sc = build_v40_scorer(all_lists, all_sets, w_val, live_earliest, engine_mode=active_mode, pair_mode=active_pf)
        win_scorers[w_val] = sc
        cands_now, _, _, _, _ = sc(latest_idx, return_df=False)
        t5_now = cands_now[:5]

        for r_k in t5_now[:3]:
            consensus_cnt[int(r_k["Kula"])] += 1

        t3_chron, ph_chron = [], []
        p_any_30 = p_both_30 = 0
        for step_i in range(eval_long - 1, -1, -1):
            t_s = latest_idx - 1 - step_i
            cands_s, _, _, _, _ = sc(t_s, return_df=False)
            nxt = all_sets[t_s + 1]
            hf = [cands_s[k]["Kula"] in nxt for k in range(3)]
            t3_chron.append(sum(1 for x in hf if x))
            ph = (1 if hf[0] else 0) + (1 if hf[1] else 0)
            ph_chron.append(ph)
            if ph >= 1:
                p_any_30 += 1
            if ph == 2:
                p_both_30 += 1

        g3_30 = _analyze_gaps([x >= 2 for x in t3_chron])
        hits_3z3_30 = sum(1 for x in t3_chron if x == 3)
        win_summary[w_val] = {
            "w_val": w_val, "power": calc_top3_power(t3_chron, ph_chron),
            "p_any_30": p_any_30, "p_both_30": p_both_30,
            "top3_2p_30": g3_30["hits"], "top3_3z3_30": hits_3z3_30,
            "top3_cycle_30": g3_30["avg_cycle"], "top3_max_30": g3_30["max_gap"], "top3_curr_30": g3_30["curr_gap"],
            "b1": int(t5_now[0]["Kula"]), "b2": int(t5_now[1]["Kula"]), "b3": int(t5_now[2]["Kula"]),
            "p1": int(t5_now[0]["pos_nr"]), "p2": int(t5_now[1]["pos_nr"]), "p3": int(t5_now[2]["pos_nr"]),
            "z1": t5_now[0]["Strefa"], "z2": t5_now[1]["Strefa"], "z3": t5_now[2]["Strefa"],
            "t1_lbl": t5_now[0]["Typ"], "t2_lbl": t5_now[1]["Typ"], "t3_lbl": t5_now[2]["Typ"],
        }

    ranked_all = sorted(all_windows, key=lambda w: win_summary[w]["power"], reverse=True)
    ranked_core = sorted(core_windows, key=lambda w: win_summary[w]["power"], reverse=True)
    ranked_short = sorted(short_windows, key=lambda w: win_summary[w]["power"], reverse=True)

    if leader_mode == "pin_7":
        best_win = 7
        src_badge = "📌 STAŁE OKNO 7"
    elif leader_mode == "pin_9":
        best_win = 9
        src_badge = "📌 STAŁE OKNO 9"
    elif leader_mode == "auto_5_9":
        best_win = ranked_core[0]
        src_badge = f"🎯 AUTO (5–9) ➔ OKNO {best_win}"
    else:
        best_win = ranked_short[0]
        src_badge = f"🎯 AUTO (5–8) ➔ OKNO {best_win}"

    w1 = win_summary[best_win]
    b1, b2, b3 = w1["b1"], w1["b2"], w1["b3"]
    pairs_3 = [tuple(sorted(pr)) for pr in combinations([b1, b2, b3], 2)]
    c1, c2, c3 = consensus_cnt[b1], consensus_cnt[b2], consensus_cnt[b3]

    # KARTA DECYZYJNA (SPŁASZCZONY HTML POD TELEFON)
    cycle_txt = f"co ~{w1['top3_cycle_30']:.1f}g" if w1["top3_2p_30"] > 0 else "brak w 30g"
    pairs_html = " &nbsp; ".join(
        f"<span style='display:inline-block; background:#e63946; color:#fff; font-weight:900; font-size:17px; "
        f"padding:3px 10px; border-radius:8px; border:2px solid #ffd166;'>{a:02d} + {b:02d}</span>"
        for a, b in pairs_3
    )

    decision_card_html = (
        f"<div style='background:linear-gradient(135deg, rgba(13,44,34,0.98) 0%, rgba(10,25,44,0.99) 100%);"
        f" border:2.5px solid #ffd166; border-radius:14px; padding:12px 14px; margin-bottom:12px; font-family:sans-serif;'>"
        f"<div style='display:flex; flex-wrap:wrap; justify-content:space-between; align-items:center; gap:6px;"
        f" background:rgba(0,0,0,0.52); border:1.5px solid #00e676; border-radius:9px; padding:7px 11px; margin-bottom:10px;'>"
        f"<div style='font-size:14px; font-weight:900; color:#00e676;'>"
        f"🎯 ZAGRAJ NA: <span style='color:#fff; background:#e63946; padding:2px 8px; border-radius:6px; font-size:16px;'>#{target_draw_id} ({target_time_str})</span>"
        f"</div>"
        f"<div style='font-size:11px; color:#ffd166; font-weight:bold;'>{src_badge} | {mode_tag}</div>"
        f"</div>"
        f"<div style='background:rgba(0,0,0,0.58); border:2px solid #00e676; border-radius:11px; padding:10px 12px; margin-bottom:10px;'>"
        f"<div style='font-size:12px; color:#00e676; font-weight:900; margin-bottom:8px;'>👑 TRÓJKA NA #{target_draw_id} (1 kupon na 3 liczby lub 3 pary):</div>"
        f"<div style='display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin-bottom:9px;'>"
        f"<div style='text-align:center;'>"
        f"<div style='font-size:30px; font-weight:900; color:#fff; background:#e63946; padding:3px 14px; border-radius:9px; border:2.5px solid #ffd166;'>{b1:02d}</div>"
        f"<div style='font-size:10px; color:#ffd166; margin-top:3px;'>#1 • P{w1['p1']:02d} • {w1['z1']}<br>{w1['t1_lbl']} ({c1}/8)</div>"
        f"</div>"
        f"<div style='text-align:center;'>"
        f"<div style='font-size:30px; font-weight:900; color:#fff; background:#e63946; padding:3px 14px; border-radius:9px; border:2.5px solid #ffd166;'>{b2:02d}</div>"
        f"<div style='font-size:10px; color:#ffd166; margin-top:3px;'>#2 • P{w1['p2']:02d} • {w1['z2']}<br>{w1['t2_lbl']} ({c2}/8)</div>"
        f"</div>"
        f"<div style='text-align:center;'>"
        f"<div style='font-size:30px; font-weight:900; color:#fff; background:#0077b6; padding:3px 14px; border-radius:9px; border:2.5px solid #00e676;'>{b3:02d}</div>"
        f"<div style='font-size:10px; color:#b9f6ca; margin-top:3px;'>#3 • P{w1['p3']:02d} • {w1['z3']}<br>{w1['t3_lbl']} ({c3}/8)</div>"
        f"</div>"
        f"</div>"
        f"<div style='line-height:32px;'>{pairs_html}</div>"
        f"</div>"
        f"<div style='background:rgba(0,0,0,0.42); border:1.5px solid #3c485e; border-radius:10px; padding:9px 12px; font-size:12px; color:#fff; line-height:1.65;'>"
        f"<b style='color:#90e0ef;'>📊 Forma Okna {best_win} (ost. 30g):</b> "
        f"2+/3: <b style='color:#00e676;'>{w1['top3_2p_30']}/30 ({w1['top3_2p_30']/eval_long*100:.0f}%)</b> | "
        f"3/3: <b style='color:#ffd166;'>{w1['top3_3z3_30']}x</b> | "
        f"Rytm: <b>{cycle_txt}</b> | MAX: <b>{w1['top3_max_30']}g</b> | Teraz: <b>{w1['top3_curr_30']}g</b><br>"
        f"🪙 1 Para: <b style='color:#ffd166;'>{b1:02d} + {b2:02d}</b> <span style='color:#9da3af;'>(30g: min.1: {w1['p_any_30']}/30, 2/2: {w1['p_both_30']}x)</span>"
        f"</div>"
        f"</div>"
    )
    st.markdown(decision_card_html, unsafe_allow_html=True)

    # HISTORIA OSTATNICH TRAFIEŃ (BEZ st.columns)
    st.markdown(f"##### 📋 Ostatnie wyniki aktywnej Trójki (Okno {best_win})")
    detail_bt = st.radio(
        "Liczba losowań:", options=[15, 20, 30, 40],
        index=1, horizontal=True, key="v402_det_bt", label_visibility="collapsed"
    )

    det_scorer = win_scorers[best_win]
    df_pred, latest_win_freq, latest_win_t1, _ = det_scorer(latest_idx, return_df=True)

    hist_rows = []
    cnt_2p3 = cnt_3z3 = cnt_2z2 = 0
    for st_i in range(detail_bt):
        t_s = latest_idx - 1 - st_i
        cands_s, _, _, _, _ = det_scorer(t_s, return_df=False)
        nxt = all_sets[t_s + 1]
        balls5 = [int(cands_s[k]["Kula"]) for k in range(5)]
        hf5 = [b in nxt for b in balls5]
        h3 = sum(1 for x in hf5[:3] if x)
        if h3 >= 2:
            cnt_2p3 += 1
        if h3 == 3:
            cnt_3z3 += 1
        if hf5[0] and hf5[1]:
            cnt_2z2 += 1

        def pill(b, hit, main_pair=True):
            if hit:
                bg = "rgba(0,230,118,0.34)" if main_pair else "rgba(0,180,216,0.38)"
                brd = "#ffd166" if main_pair else "#00e676"
                return f"<span style='display:inline-block; min-width:29px; text-align:center; padding:2px 4px; border:2px solid {brd}; border-radius:5px; background:{bg}; color:#fff; font-weight:900; font-size:12px;'>{b:02d}</span>"
            return f"<span style='display:inline-block; min-width:29px; text-align:center; padding:2px 4px; border:1px solid #2b303c; border-radius:5px; background:#151821; color:#9da3af; font-size:12px;'>{b:02d}</span>"

        if h3 == 3:
            res_badge = "<span style='background:#ffd166; color:#000; font-weight:900; padding:2px 6px; border-radius:5px; font-size:11px;'>🏆 3/3</span>"
            row_bg = "background:rgba(255,209,102,0.12);"
        elif h3 == 2:
            res_badge = "<span style='background:rgba(0,230,118,0.28); color:#00e676; border:1px solid #00e676; font-weight:900; padding:2px 6px; border-radius:5px; font-size:11px;'>✅ 2/3</span>"
            row_bg = "background:rgba(0,230,118,0.08);"
        elif h3 == 1:
            res_badge = "<span style='color:#ffd166; font-size:11px;'>1/3</span>"
            row_bg = ""
        else:
            res_badge = "<span style='color:#6c7385; font-size:11px;'>0/3</span>"
            row_bg = ""

        hist_rows.append(
            f"<tr style='border-bottom:1px solid #262a34; {row_bg}'>"
            f"<td style='padding:5px 6px; color:#fff; font-weight:bold; font-size:11px; white-space:nowrap;'>#{all_ids[t_s+1]} <span style='color:#8a94a6; font-weight:normal; font-size:10px;'>({all_times[t_s+1]})</span></td>"
            f"<td style='padding:5px 4px; text-align:center; white-space:nowrap;'>{pill(balls5[0], hf5[0], True)} {pill(balls5[1], hf5[1], True)} {pill(balls5[2], hf5[2], False)}</td>"
            f"<td style='padding:5px 6px; text-align:center; white-space:nowrap;'>{res_badge}</td>"
            f"<td style='padding:5px 6px; text-align:center; color:#8a94a6; font-size:11px; white-space:nowrap;'>{balls5[3]:02d}{'🟩' if hf5[3] else ''}|{balls5[4]:02d}{'🟩' if hf5[4] else ''}</td>"
            f"</tr>"
        )

    st.caption(
        f"Ost. **{detail_bt}** gier (Okno {best_win}): **2+/3: {cnt_2p3}/{detail_bt} ({cnt_2p3/detail_bt*100:.0f}%)**, "
        f"**3/3: {cnt_3z3}x** | Sama para `#1+#2` (2/2): **{cnt_2z2}x**."
    )

    hist_html = (
        f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
        f"body {{ margin:0; padding:0; background:#0e1117; font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; }}"
        f".tc {{ max-height:400px; overflow:auto; border:1.5px solid #333945; border-radius:9px; }}"
        f"table {{ width:100%; border-collapse:collapse; }}"
        f"thead {{ position:sticky; top:0; background:#161922; z-index:20; border-bottom:2px solid #333945; }}"
        f"th {{ padding:7px 5px; text-align:center; color:#ffd166; font-size:11px; white-space:nowrap; }}"
        f"</style></head><body><div class='tc'><table><thead><tr>"
        f"<th style='text-align:left;'>Losowanie</th><th>Trójka (#1–#3)</th><th>Wynik</th><th style='color:#9da3af;'>#4|#5</th>"
        f"</tr></thead><tbody>{''.join(hist_rows)}</tbody></table></div></body></html>"
    )
    components.html(hist_html, height=415, scrolling=False)

    # WERYFIKACJA V40 NA WSPÓLNEJ PRÓBCE (IDENTYCZNA JAK W ARENIE)
    ab_max = latest_idx - shared_warmup
    with st.expander(f"⚡ Weryfikacja V40 na całej bazie ({ab_max} gier — ta sama próbka co Arena)", expanded=False):
        if st.button(f"⚡ Zweryfikuj Trójki V40 ({ab_max} gier)", type="primary", use_container_width=True, key="v402_btn_sim"):
            prog_f = st.progress(0, text=f"Przeliczam okna 5–9 na {ab_max} grach...")
            base_t = shared_warmup - eval_long
            hist_len = ab_max + eval_long

            sim_scorers = {}
            for i_w, wv in enumerate(core_windows):
                sim_scorers[wv] = build_v40_scorer(all_lists, all_sets, wv, base_t, engine_mode=active_mode, pair_mode=active_pf)
                prog_f.progress(0.08 * (i_w + 1))

            hist_t3 = {w: [0] * hist_len for w in core_windows}
            hist_ph = {w: [0] * hist_len for w in core_windows}
            hist_b4 = {w: [None] * hist_len for w in core_windows}

            for i_w, wv in enumerate(core_windows):
                sc_w = sim_scorers[wv]
                for idx_h in range(hist_len):
                    t_c = base_t + idx_h
                    cands_c, _, _, _, _ = sc_w(t_c, return_df=False)
                    b4 = [int(cands_c[k]["Kula"]) for k in range(4)]
                    hist_b4[wv][idx_h] = b4
                    nxt = all_sets[t_c + 1]
                    hist_t3[wv][idx_h] = sum(1 for b in b4[:3] if b in nxt)
                    hist_ph[wv][idx_h] = (1 if b4[0] in nxt else 0) + (1 if b4[1] in nxt else 0)
                prog_f.progress(0.40 + 0.08 * (i_w + 1))

            strat_defs = [
                ("o7_t3", "📌 Okno 7 (3)"),
                ("o9_t3", "📌 Okno 9 (3)"),
                ("auto59_t3", "🎯 Auto 5–9 (3)"),
                ("auto58_t3", "🎯 Auto 5–8 (3)"),
                ("auto59_t4", "🔥 Auto 5–9 (4)"),
                ("o7_1p", "🪙 Okno 7 (1p)"),
            ]
            s_flags = {k: [] for k, _ in strat_defs}
            s_3z3 = {k: 0 for k, _ in strat_defs}
            s_pairs_tot = {k: 0 for k, _ in strat_defs}
            s_pair_wins = {k: 0 for k, _ in strat_defs}

            for ci in range(ab_max):
                idx_h = eval_long + ci
                t_c = shared_warmup + ci
                nxt = all_sets[t_c + 1]

                best_59 = max(core_windows, key=lambda w: calc_top3_power(hist_t3[w][idx_h - eval_long : idx_h], hist_ph[w][idx_h - eval_long : idx_h]))
                best_58 = max(short_windows, key=lambda w: calc_top3_power(hist_t3[w][idx_h - eval_long : idx_h], hist_ph[w][idx_h - eval_long : idx_h]))

                b59, b58, b7, b9 = hist_b4[best_59][idx_h], hist_b4[best_58][idx_h], hist_b4[7][idx_h], hist_b4[9][idx_h]
                p_sets = {
                    "o7_t3": [tuple(sorted(pr)) for pr in combinations(b7[:3], 2)],
                    "o9_t3": [tuple(sorted(pr)) for pr in combinations(b9[:3], 2)],
                    "auto59_t3": [tuple(sorted(pr)) for pr in combinations(b59[:3], 2)],
                    "auto58_t3": [tuple(sorted(pr)) for pr in combinations(b58[:3], 2)],
                    "auto59_t4": [tuple(sorted(pr)) for pr in combinations(b59[:4], 2)],
                    "o7_1p": [tuple(sorted((b7[0], b7[1])))],
                }
                for sk, _ in strat_defs:
                    plist = p_sets[sk]
                    s_pairs_tot[sk] += len(plist)
                    wh = sum(1 for a, b in plist if (a in nxt and b in nxt))
                    s_pair_wins[sk] += wh
                    s_flags[sk].append(wh >= 1)
                    if wh >= 3:
                        s_3z3[sk] += 1
                if ci % 200 == 0:
                    prog_f.progress(min(0.99, 0.80 + 0.19 * (ci / ab_max)))
            prog_f.progress(1.0)
            prog_f.empty()

            sim_rows = []
            for sk, lbl in strat_defs:
                g = _analyze_gaps(s_flags[sk])
                eff = (s_pair_wins[sk] / max(1, s_pairs_tot[sk])) * 100.0
                sim_rows.append({
                    "Strategia": lbl,
                    "raw_eff": eff,
                    "2+/3 (%)": f"{g['hits']}x ({g['hits']/ab_max*100:.1f}%)",
                    "3/3": f"{s_3z3[sk]}x" if sk != "o7_1p" else "—",
                    "Śr. / MAX": f"{g['avg_gap']:.1f}g / {g['max_gap']}g",
                    "Na 100 par": f"{eff:.2f}%",
                })

            best_s = max(sim_rows, key=lambda r: r["raw_eff"])
            sim_rows.append({
                "Strategia": "🎲 Teoria (3)",
                "raw_eff": 7.87,
                "2+/3 (%)": f"~{ab_max*0.1944:.0f}x (19.4%)",
                "3/3": f"~{ab_max*0.0208:.0f}x",
                "Śr. / MAX": "4.1g / ~23g",
                "Na 100 par": "7.87%",
            })
            st.session_state["v402_sim_df"] = pd.DataFrame(sim_rows).drop(columns=["raw_eff"])
            st.session_state["v402_sim_msg"] = (
                f"⚡ **V40 ({ab_max}g):** Lider: **{best_s['Strategia']}** — "
                f"`2+/3`: **{best_s['2+/3 (%)']}**, `3/3`: **{best_s['3/3']}**, "
                f"przerwa: **{best_s['Śr. / MAX']}**, jakość: **{best_s['Na 100 par']}** (teoria `7.87%`)."
            )

        if "v402_sim_msg" in st.session_state:
            st.success(st.session_state["v402_sim_msg"])
        if "v402_sim_df" in st.session_state:
            st.dataframe(st.session_state["v402_sim_df"], hide_index=True, use_container_width=True)

    # SZCZEGÓŁY: 8 OKIEN + RANKING 20 LICZB + NAJCZĘSTSZE — W PEŁNI PIONOWO!
    with st.expander(f"📊 8 Okien (5–15) + Pełny Ranking (Okno {best_win}) + Najczęstsze", expanded=False):
        st.markdown("##### 📊 Zestawienie 8 Okien (ost. 30g)")
        ov_rows = []
        for w_val in ranked_all:
            wi = win_summary[w_val]
            ov_rows.append({
                "Okno": f"🎯 O.{w_val}" if w_val == best_win else f"O.{w_val}",
                "Trójka": f"{wi['b1']:02d}, {wi['b2']:02d}, {wi['b3']:02d}",
                "2+/3": f"{wi['top3_2p_30']}/30 ({wi['top3_2p_30']/eval_long*100:.0f}%)",
                "3/3": f"{wi['top3_3z3_30']}x",
                "MAX/Ter.": f"{wi['top3_max_30']}g/{wi['top3_curr_30']}g",
            })
        st.dataframe(pd.DataFrame(ov_rows), hide_index=True, use_container_width=True)

        st.markdown(f"##### 📋 Ranking 20 liczb (Okno {best_win})")
        df_rank_mob = df_pred[["Rank", "Kula_lbl", "Poz.", "Score", "Status"]].rename(
            columns={"Rank": "#", "Kula_lbl": "Kula", "Score": "Pkt"}
        )
        st.dataframe(df_rank_mob, hide_index=True, use_container_width=True, height=380, key="v402_rank_tbl")

        st.markdown(f"##### 🔥 Najczęstsze w Oknie {best_win}")
        curr_set_now = all_sets[latest_idx]
        hot_rows = []
        for b_num in range(1, 71):
            fc = latest_win_freq[b_num]
            if fc == 0:
                continue
            in_l = (b_num in curr_set_now)
            pos_l = (all_lists[latest_idx].index(b_num) + 1) if in_l else None
            hot_rows.append({
                "Kula": b_num, "f_r": fc, "t1_r": latest_win_t1[b_num], "in_r": 1 if in_l else 0,
                "W oknie": f"{fc}x ({fc/best_win*100:.0f}%)",
                "T+1": f"{latest_win_t1[b_num]}x",
                "Gra?": f"✅ P{pos_l:02d}" if in_l else "⏳",
            })
        df_hot = pd.DataFrame(hot_rows).sort_values(
            by=["t1_r", "f_r", "in_r"], ascending=[False, False, False], kind="mergesort"
        ).head(20).drop(columns=["f_r", "t1_r", "in_r"])
        st.dataframe(df_hot, hide_index=True, use_container_width=True, height=360, key="v402_hot_tbl")


# =====================================================================
# ZAKŁADKA 2: ARENA 5 STRATEGII (WSPÓLNY SILNIK O.7 + TA SAMA PRÓBKA)
# =====================================================================
def render_strategy_arena(df_full, shared_o7_live, shared_warmup):
    n_draws = len(df_full)
    all_lists = df_full["numbers_list"].tolist()
    all_sets = df_full["numbers_set"].tolist()
    all_ids = df_full["draw_id"].tolist()
    all_times = df_full["draw_time"].tolist()
    latest_idx = n_draws - 1

    last_draw_id = int(all_ids[latest_idx])
    target_draw_id = last_draw_id + 1
    last_time_str = str(all_times[latest_idx]).strip()
    target_time_str, _, _ = _check_draw_freshness(last_time_str)

    st.caption("5 niezależnych strategii dla **3 liczb** bez podglądania przyszłości (`Powtórki V40` współdzieli silnik ze Stałym Oknem 7).")

    strat_meta = [
        ("v40", "🔁 Powtórki V40 (O.7)", "#ffd166"),
        ("sleep", "😴 Najdłużej Śpiące", "#4cc9f0"),
        ("markov", "🔗 Następniki Markowa", "#c77dff"),
        ("cooc", "🤝 Towarzysze (Pary)", "#00e676"),
        ("mix21", "⚡ Miks 2+1", "#ff9f1c"),
    ]

    def run_5_strategies(eval_start_idx, reuse_scorer=None):
        v40_sc = reuse_scorer if reuse_scorer is not None else build_v40_scorer(
            all_lists, all_sets, w_size=7, earliest_eval_idx=eval_start_idx, engine_mode="hybrid", pair_mode="mixed_div"
        )

        last_seen = [-1] * 71
        ball_cnt = [0] * 71
        out_cnt = [0] * 71
        cooc = [[0] * 71 for _ in range(71)]
        trans = [[0] * 71 for _ in range(71)]

        def step_state(t_i):
            curr = all_lists[t_i]
            for b in curr:
                last_seen[b] = t_i
                ball_cnt[b] += 1
            for i in range(20):
                bi = curr[i]
                rc = cooc[bi]
                for j in range(i + 1, 20):
                    bj = curr[j]
                    rc[bj] += 1
                    cooc[bj][bi] += 1
            if t_i >= 1:
                prev = all_lists[t_i - 1]
                for a in prev:
                    out_cnt[a] += 1
                    rt = trans[a]
                    for b in curr:
                        rt[b] += 1

        for t_i in range(eval_start_idx):
            step_state(t_i)

        picks_by_strat = {k: [] for k, _, _ in strat_meta}
        live_picks = {}
        live_notes = {}

        for t_c in range(eval_start_idx, n_draws):
            step_state(t_c)
            curr = all_lists[t_c]

            cands_v40, _, _, _, _ = v40_sc(t_c, return_df=False)
            p_v40 = [int(cands_v40[0]["Kula"]), int(cands_v40[1]["Kula"]), int(cands_v40[2]["Kula"])]

            sleep_ranked = sorted(
                range(1, 71),
                key=lambda b: (-(t_c - last_seen[b] if last_seen[b] >= 0 else t_c + 1), ball_cnt[b], b)
            )
            p_sleep = sleep_ranked[:3]

            m_scores = [0.0] * 71
            for x in curr:
                oc = out_cnt[x]
                if oc > 0:
                    inv = 1.0 / oc
                    rt = trans[x]
                    for y in range(1, 71):
                        if rt[y]:
                            m_scores[y] += rt[y] * inv
            p_markov = sorted(range(1, 71), key=lambda y: (-m_scores[y], -ball_cnt[y], y))[:3]

            anchor = p_v40[0]
            rc_anchor = cooc[anchor]
            comp_ranked = sorted(
                (b for b in range(1, 71) if b != anchor),
                key=lambda b: (-rc_anchor[b], -ball_cnt[b], b)
            )
            p_cooc = [anchor, comp_ranked[0], comp_ranked[1]]
            p_mix = [p_v40[0], p_v40[1], p_sleep[0]]

            bundle = {
                "v40": p_v40, "sleep": p_sleep, "markov": p_markov,
                "cooc": p_cooc, "mix21": p_mix,
            }

            if t_c < latest_idx:
                for sk, blist in bundle.items():
                    picks_by_strat[sk].append((t_c, blist))
            else:
                live_picks = bundle
                g_sl = [t_c - last_seen[b] if last_seen[b] >= 0 else n_draws for b in p_sleep]
                live_notes = {
                    "v40": "Okno 7 (spójne z Kartą Decyzyjną)",
                    "sleep": f"przerwy: {g_sl[0]}g · {g_sl[1]}g · {g_sl[2]}g",
                    "markov": f"po zestawie #{last_draw_id}",
                    "cooc": f"baza {anchor:02d} + pary ({rc_anchor[p_cooc[1]]}x, {rc_anchor[p_cooc[2]]}x)",
                    "mix21": f"V40 ({p_v40[0]:02d},{p_v40[1]:02d}) + śpiąca {p_sleep[0]:02d} ({g_sl[0]}g)",
                }

        sleep_radar_rows = []
        top10_sleep = sorted(
            range(1, 71),
            key=lambda b: (-(latest_idx - last_seen[b] if last_seen[b] >= 0 else n_draws), ball_cnt[b], b)
        )[:10]
        for b in top10_sleep:
            gap_now = (latest_idx - last_seen[b]) if last_seen[b] >= 0 else n_draws
            avg_g = (n_draws - ball_cnt[b]) / max(1, ball_cnt[b])
            last_str = f"#{all_ids[last_seen[b]]}" if last_seen[b] >= 0 else "brak"
            sleep_radar_rows.append({
                "Kula": b, "Nie była": f"{gap_now}g", "Śr.": f"{avg_g:.1f}g", "Ostatnio": last_str,
            })

        return picks_by_strat, live_picks, live_notes, pd.DataFrame(sleep_radar_rows)

    recent_start = max(40, latest_idx - 30)
    rec_picks, live_picks, live_notes, df_sleep_radar = run_5_strategies(recent_start, reuse_scorer=shared_o7_live)

    cards_html_parts = []
    for sk, s_name, s_col in strat_meta:
        hist_30 = rec_picks[sk]
        n30 = max(1, len(hist_30))
        h2_30 = h3_30 = 0
        for t_c, blist in hist_30:
            nxt = all_sets[t_c + 1]
            hc = sum(1 for b in blist if b in nxt)
            if hc >= 2:
                h2_30 += 1
            if hc == 3:
                h3_30 += 1

        pills = " ".join(
            f"<span style='display:inline-block; min-width:38px; text-align:center; background:#e63946; color:#fff; "
            f"font-weight:900; font-size:18px; padding:3px 8px; border-radius:8px; border:2px solid {s_col};'>{b:02d}</span>"
            for b in live_picks[sk]
        )
        cards_html_parts.append(
            f"<div style='background:#131722; border-left:4px solid {s_col}; border-top:1px solid #2a3040; "
            f"border-right:1px solid #2a3040; border-bottom:1px solid #2a3040; border-radius:10px; padding:9px 11px; margin-bottom:8px;'>"
            f"<div style='display:flex; justify-content:space-between; align-items:center; gap:6px; margin-bottom:6px;'>"
            f"<span style='font-size:13px; font-weight:900; color:{s_col};'>{s_name}</span>"
            f"<span style='font-size:11px; color:#d0d7de; background:#1e2536; padding:2px 6px; border-radius:6px; white-space:nowrap;'>"
            f"30g: <b>{h2_30}/{n30}</b> ({h2_30/n30*100:.0f}%) | 3/3: <b>{h3_30}x</b></span>"
            f"</div>"
            f"<div style='display:flex; flex-wrap:wrap; align-items:center; justify-content:space-between; gap:6px;'>"
            f"<div style='display:flex; gap:6px;'>{pills}</div>"
            f"<div style='font-size:11px; color:#9da3af;'>{live_notes[sk]}</div>"
            f"</div></div>"
        )

    st.markdown(f"##### 📱 Typy 5 Strategii na #{target_draw_id} ({target_time_str})")
    st.markdown("".join(cards_html_parts), unsafe_allow_html=True)

    arena_n = latest_idx - shared_warmup
    if st.button(
        f"🏟️ Porównaj 5 strategii na całej bazie ({arena_n} gier)",
        type="primary", use_container_width=True, key="v402_arena_run_btn"
    ):
        with st.spinner(f"Liczę krocząco 5 strategii na {arena_n} losowaniach..."):
            full_picks, _, _, _ = run_5_strategies(shared_warmup, reuse_scorer=None)
            rows_arena = []
            for sk, s_name, _ in strat_meta:
                plist = full_picks[sk]
                flags_2p = []
                cnt_3z3 = pair_wins = 0
                pair_tot = len(plist) * 3

                for t_c, blist in plist:
                    nxt = all_sets[t_c + 1]
                    hc = sum(1 for b in blist if b in nxt)
                    flags_2p.append(hc >= 2)
                    if hc == 3:
                        cnt_3z3 += 1
                        pair_wins += 3
                    elif hc == 2:
                        pair_wins += 1

                g = _analyze_gaps(flags_2p)
                eff_100 = (pair_wins / max(1, pair_tot)) * 100.0
                rows_arena.append({
                    "Strategia": s_name.split(" (")[0],
                    "raw_eff": eff_100,
                    "2+/3 (%)": f"{g['hits']}x ({g['hits']/arena_n*100:.1f}%)",
                    "3/3": f"{cnt_3z3}x",
                    "Śr. / MAX": f"{g['avg_gap']:.1f}g / {g['max_gap']}g",
                    "Na 100 par": f"{eff_100:.2f}%",
                })

            best_row = max(rows_arena, key=lambda r: r["raw_eff"])
            rows_arena.append({
                "Strategia": "🎲 Teoria Keno",
                "raw_eff": 7.87,
                "2+/3 (%)": f"~{arena_n*0.1944:.0f}x (19.4%)",
                "3/3": f"~{arena_n*0.0208:.0f}x",
                "Śr. / MAX": "4.1g / ~23g",
                "Na 100 par": "7.87%",
            })

            st.session_state["v402_arena_df"] = pd.DataFrame(rows_arena).drop(columns=["raw_eff"])
            st.session_state["v402_arena_msg"] = (
                f"🏆 **Arena ({arena_n}g):** Lider: **{best_row['Strategia']}** — "
                f"`2+/3`: **{best_row['2+/3 (%)']}**, `3/3`: **{best_row['3/3']}**, "
                f"przerwa: **{best_row['Śr. / MAX']}**, jakość: **{best_row['Na 100 par']}** (teoria `7.87%`)."
            )

    if "v402_arena_msg" in st.session_state:
        st.success(st.session_state["v402_arena_msg"])
    if "v402_arena_df" in st.session_state:
        st.dataframe(st.session_state["v402_arena_df"], hide_index=True, use_container_width=True)

    with st.expander("😴 Radar Śpiących (Top 10 z 70) + Ostatnie 20 gier", expanded=False):
        st.markdown("##### 😴 10 kul z najdłuższą przerwą")
        st.dataframe(df_sleep_radar, hide_index=True, use_container_width=True)

        st.markdown("##### 📋 Ostatnie 20 losowań — wybierz strategię")
        s_labels = {s_name.split(" (")[0]: sk for sk, s_name, _ in strat_meta}
        sel_s_lbl = st.radio(
            "Strategia:", options=list(s_labels.keys()), index=0,
            horizontal=True, key="v402_arena_hist_pick", label_visibility="collapsed"
        )
        sel_sk = s_labels[sel_s_lbl]
        h_rows = []
        for t_c, blist in rec_picks[sel_sk][-20:][::-1]:
            nxt = all_sets[t_c + 1]
            hc = sum(1 for b in blist if b in nxt)
            b_str = " · ".join(f"{b:02d}{'🟩' if b in nxt else ''}" for b in blist)
            res_str = "🏆 3/3" if hc == 3 else ("✅ 2/3" if hc == 2 else f"{hc}/3")
            h_rows.append({
                "Losowanie": f"#{all_ids[t_c + 1]} ({all_times[t_c + 1]})",
                "Trójka": b_str,
                "Wynik": res_str,
            })
        st.dataframe(pd.DataFrame(h_rows), hide_index=True, use_container_width=True)


# =====================================================================
# ZAKŁADKA 3: AUDYT LOSOWOŚCI (W PEŁNI PIONOWY POD SMARTFON)
# =====================================================================
def render_randomness_audit(df_full):
    n_draws = len(df_full)
    if n_draws < 50:
        st.warning(f"Za mało danych do audytu ({n_draws} losowań; wymagane min. 50).")
        return

    st.caption(f"Weryfikacja losowości na **{n_draws}** losowaniach. **p ≥ 0.05** = zgodne z losowością; **p < 0.05** = odchylenie.")

    if not st.button(f"🧪 Uruchom Audyt Losowości ({n_draws} gier)", type="primary", use_container_width=True, key="v402_audit_run_btn"):
        if "v402_audit_res" not in st.session_state:
            return
    else:
        def norm_p_two_sided(z_val):
            return math.erfc(abs(z_val) / math.sqrt(2.0))

        def chi2_p_right(x_val, df_val):
            if x_val <= 0:
                return 1.0
            try:
                from scipy.stats import chi2
                return float(chi2.sf(x_val, df_val))
            except Exception:
                a = 2.0 / (9.0 * df_val)
                z = ((x_val / df_val) ** (1.0 / 3.0) - (1.0 - a)) / math.sqrt(a)
                return 0.5 * math.erfc(z / math.sqrt(2.0))

        all_lists = df_full["numbers_list"].tolist()
        all_sets = df_full["numbers_set"].tolist()
        p_base = 20.0 / 70.0
        q_base = 50.0 / 70.0

        counts = [0] * 71
        for d_set in all_sets:
            for b in d_set:
                counts[b] += 1

        exp_ball = n_draws * p_base
        se_ball = math.sqrt(n_draws * p_base * q_base)
        chi2_naive = sum(((counts[b] - exp_ball) ** 2) / exp_ball for b in range(1, 71))
        chi2_stat = chi2_naive * (69.0 / 50.0)
        p_chi2 = chi2_p_right(chi2_stat, 69)

        ball_rows = []
        for b in range(1, 71):
            z_b = (counts[b] - exp_ball) / se_ball
            ball_rows.append({
                "Kula": b,
                "raw_cnt": counts[b],
                "Traf. (%)": f"{counts[b]} ({counts[b] / n_draws * 100:.1f}%)",
                "Z": round(z_b, 2),
                "p-val": round(norm_p_two_sided(z_b), 3),
            })
        df_balls_sorted = pd.DataFrame(ball_rows).sort_values("raw_cnt", ascending=False).drop(columns=["raw_cnt"])
        n_balls_sig = sum(1 for r in ball_rows if abs(r["Z"]) >= 1.96)

        mu_rep = (20.0 * 20.0) / 70.0
        var_rep = 10000.0 / 3381.0

        reps_t1 = [len(all_sets[i].intersection(all_sets[i + 1])) for i in range(n_draws - 1)]
        n_t1 = len(reps_t1)
        avg_r1 = sum(reps_t1) / n_t1
        z_r1 = (avg_r1 - mu_rep) / math.sqrt(var_rep / n_t1)
        p_r1 = norm_p_two_sided(z_r1)

        reps_t2 = [len(all_sets[i].intersection(all_sets[i + 2])) for i in range(n_draws - 2)]
        n_t2 = len(reps_t2)
        avg_r2 = sum(reps_t2) / n_t2
        z_r2 = (avg_r2 - mu_rep) / math.sqrt(var_rep / n_t2)
        p_r2 = norm_p_two_sided(z_r2)

        hit_after_in = sum(reps_t1)
        prob_after_in = hit_after_in / (n_t1 * 20)
        prob_after_out = (n_t1 * 20 - hit_after_in) / (n_t1 * 50)

        win_len = 7
        bucket_tot = {k: 0 for k in range(5)}
        bucket_hit = {k: 0 for k in range(5)}
        freq_win = [0] * 71
        for i in range(win_len):
            for b in all_sets[i]:
                freq_win[b] += 1

        for t_i in range(win_len - 1, n_draws - 1):
            nxt_set = all_sets[t_i + 1]
            for b in range(1, 71):
                bk = freq_win[b] if freq_win[b] < 4 else 4
                bucket_tot[bk] += 1
                if b in nxt_set:
                    bucket_hit[bk] += 1
            for b in all_sets[t_i - win_len + 1]:
                freq_win[b] -= 1
            for b in nxt_set:
                freq_win[b] += 1

        bucket_labels = {0: "0x (zimna)", 1: "1x", 2: "2x (norma)", 3: "3x", 4: "4x+ (gorąca)"}
        hot_rows = []
        for bk in range(5):
            tot_b = bucket_tot[bk]
            if tot_b == 0:
                continue
            rate_b = bucket_hit[bk] / tot_b
            z_bk = (rate_b - p_base) / math.sqrt(p_base * q_base / tot_b)
            hot_rows.append({
                "Stan (7g)": bucket_labels[bk],
                "Traf.": f"{rate_b * 100:.2f}%",
                "vs 28.6%": f"{(rate_b - p_base) * 100:+.2f}",
                "p-val": round(norm_p_two_sided(z_bk), 3),
            })

        pos_hits = [0] * 20
        for i in range(n_draws - 1):
            curr_l = all_lists[i]
            nxt_s = all_sets[i + 1]
            for p_idx in range(20):
                if curr_l[p_idx] in nxt_s:
                    pos_hits[p_idx] += 1

        pos_rows = []
        se_pos = math.sqrt(p_base * q_base / n_t1)
        for p_idx in range(20):
            rate_p = pos_hits[p_idx] / n_t1
            z_p = (rate_p - p_base) / se_pos
            pos_rows.append({
                "Poz.": f"P{p_idx + 1:02d}",
                "Traf. (%)": f"{rate_p * 100:.1f}%",
                "Z": round(z_p, 2),
                "p-val": round(norm_p_two_sided(z_p), 3),
            })
        df_pos = pd.DataFrame(pos_rows).sort_values("Z", ascending=False)
        n_pos_sig = sum(1 for r in pos_rows if abs(r["Z"]) >= 1.96)

        st.session_state["v402_audit_res"] = {
            "chi2_stat": chi2_stat, "p_chi2": p_chi2, "n_balls_sig": n_balls_sig,
            "avg_r1": avg_r1, "p_r1": p_r1, "avg_r2": avg_r2, "p_r2": p_r2,
            "prob_after_in": prob_after_in, "prob_after_out": prob_after_out,
            "df_top_balls": df_balls_sorted.head(5), "df_bot_balls": df_balls_sorted.tail(5),
            "df_hot": pd.DataFrame(hot_rows), "df_pos": df_pos, "n_pos_sig": n_pos_sig,
        }

    res = st.session_state["v402_audit_res"]

    def verdict(p_val):
        return "✅ Losowe" if p_val >= 0.05 else "⚠️ p<0.05"

    summary_df = pd.DataFrame([
        {"Test": "1. Równom. 1–70", "Wynik": f"χ²={res['chi2_stat']:.1f} (~69)", "p-val": f"{res['p_chi2']:.3f}", "Ocena": verdict(res["p_chi2"])},
        {"Test": "2a. Powt. T➔T+1", "Wynik": f"{res['avg_r1']:.2f} (5.71)", "p-val": f"{res['p_r1']:.3f}", "Ocena": verdict(res["p_r1"])},
        {"Test": "2b. Echo T➔T+2", "Wynik": f"{res['avg_r2']:.2f} (5.71)", "p-val": f"{res['p_r2']:.3f}", "Ocena": verdict(res["p_r2"])},
        {"Test": "2c. Autokor. 1", "Wynik": f"{res['prob_after_in']*100:.1f}% vs {res['prob_after_out']*100:.1f}%", "p-val": f"{res['p_r1']:.3f}", "Ocena": verdict(res["p_r1"])},
    ])

    st.markdown("##### 📋 Główne testy losowości")
    st.dataframe(summary_df, hide_index=True, use_container_width=True)

    st.markdown("##### 🔥 Test 3: Gorące vs zimne kule (okno 7g)")
    st.dataframe(res["df_hot"], hide_index=True, use_container_width=True)

    st.markdown(f"##### 🎯 Test 4: Pozycje 1–20 (istotnych: {res['n_pos_sig']}/20, losowo ~1)")
    st.dataframe(res["df_pos"], hide_index=True, use_container_width=True, height=320)

    st.markdown(f"##### 🎱 Skrajne kule 1–70 (poza ±1.96σ: {res['n_balls_sig']}/70, losowo ~3.5)")
    st.caption("5 najczęstszych:")
    st.dataframe(res["df_top_balls"], hide_index=True, use_container_width=True)
    st.caption("5 najrzadszych:")
    st.dataframe(res["df_bot_balls"], hide_index=True, use_container_width=True)


# =====================================================================
# GŁÓWNY PANEL V40.2 MOBILE: PASEK AKTUALNOŚCI + ODŚWIEŻ + 3 ZAKŁADKI
# =====================================================================
def render_v402_mobile_panel(df_full):
    st.divider()
    n_draws = len(df_full)
    if n_draws < 110:
        st.warning(f"Za mało danych w bazie ({n_draws}), aby uruchomić panel V40.2 (wymagane min. 110 losowań).")
        return

    all_lists = df_full["numbers_list"].tolist()
    all_sets = df_full["numbers_set"].tolist()
    all_ids = df_full["draw_id"].tolist()
    all_times = df_full["draw_time"].tolist()
    latest_idx = n_draws - 1

    last_draw_id = int(all_ids[latest_idx])
    target_draw_id = last_draw_id + 1
    last_time_str = str(all_times[latest_idx]).strip()
    target_time_str, delay_min, now_str = _check_draw_freshness(last_time_str)

    # Pasek aktualności + ręczne odświeżenie
    if st.button("🔄 Odśwież wyniki teraz", type="primary", use_container_width=True, key="v402_refresh_now_btn"):
        try:
            st.cache_data.clear()
        except Exception:
            pass
        for k_clr in ["v402_sim_df", "v402_sim_msg", "v402_arena_df", "v402_arena_msg", "v402_audit_res"]:
            st.session_state.pop(k_clr, None)
        st.rerun()

    if delay_min is not None and delay_min >= 1.0:
        st.warning(
            f"⏰ **Uwaga ({now_str}):** docelowe losowanie **#{target_draw_id} ({target_time_str})** prawdopodobnie już się zamknęło "
            f"(ostatnie pobrane: #{last_draw_id} z {last_time_str}). Kliknij **„Odśwież wyniki teraz”**, aby dociągnąć nowe wyniki."
        )
    elif delay_min is not None:
        st.success(f"🟢 **Dane aktualne ({now_str}):** ostatnie losowanie **#{last_draw_id} ({last_time_str})** ➔ typ na **#{target_draw_id} ({target_time_str})**.")

    # Wspólna próbka testowa i jednorazowe zbudowanie silnika Okna 7 dla widoku na żywo
    shared_warmup = max(70, min(100, n_draws // 5))
    live_earliest = max(35, latest_idx - 42)
    shared_o7_live = build_v40_scorer(
        all_lists, all_sets, w_size=7, earliest_eval_idx=live_earliest, engine_mode="hybrid", pair_mode="mixed_div"
    )

    tab_dec, tab_arena, tab_audit = st.tabs([
        "🎯 Decyzja (O.7)",
        "🏟️ Arena 5 Strategii",
        "🧪 Audyt Losowości",
    ])

    with tab_dec:
        render_prediction_algorithm(df_full, shared_o7_live=shared_o7_live, shared_warmup=shared_warmup)

    with tab_arena:
        render_strategy_arena(df_full, shared_o7_live=shared_o7_live, shared_warmup=shared_warmup)

    with tab_audit:
        render_randomness_audit(df_full)


# Wywołanie całego panelu V40.2 Mobile:
render_v402_mobile_panel(df)
