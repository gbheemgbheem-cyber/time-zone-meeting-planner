from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import altair as alt
import pandas as pd
import streamlit as st
from fpdf import FPDF
from fpdf.fonts import FontFace

# Countries with several time zones are listed by city
TIMEZONES = {
    "India 🇮🇳": "Asia/Kolkata",
    "UK 🇬🇧": "Europe/London",
    "USA 🇺🇸 (New York)": "America/New_York",
    "USA 🇺🇸 (Los Angeles)": "America/Los_Angeles",
    "Canada 🇨🇦 (Toronto)": "America/Toronto",
    "Brazil 🇧🇷 (Sao Paulo)": "America/Sao_Paulo",
    "Germany 🇩🇪": "Europe/Berlin",
    "France 🇫🇷": "Europe/Paris",
    "South Africa 🇿🇦": "Africa/Johannesburg",
    "UAE 🇦🇪": "Asia/Dubai",
    "Singapore 🇸🇬": "Asia/Singapore",
    "China 🇨🇳": "Asia/Shanghai",
    "Japan 🇯🇵": "Asia/Tokyo",
    "Australia 🇦🇺 (Sydney)": "Australia/Sydney",
    "New Zealand 🇳🇿": "Pacific/Auckland",
}

PRESETS = {
    "US + UK + India": {
        "source": "India 🇮🇳",
        "participants": ["UK 🇬🇧", "USA 🇺🇸 (New York)", "USA 🇺🇸 (Los Angeles)"],
    },
    "EMEA + APAC": {
        "source": "UK 🇬🇧",
        "participants": ["Germany 🇩🇪", "UAE 🇦🇪", "India 🇮🇳", "Singapore 🇸🇬", "Japan 🇯🇵"],
    },
    "Americas": {
        "source": "USA 🇺🇸 (New York)",
        "participants": ["USA 🇺🇸 (Los Angeles)", "Canada 🇨🇦 (Toronto)", "Brazil 🇧🇷 (Sao Paulo)"],
    },
}

DURATION_OPTIONS = {
    "30m": 30,
    "45m": 45,
    "1h": 60,
    "1.5h": 90,
}


def ascii_clean(text):
    return "".join(ch for ch in text if ord(ch) < 256).replace("  ", " ").strip()


def format_clock(dt, clock_format):
    return dt.strftime("%H:%M") if clock_format == "24-hour" else dt.strftime("%I:%M %p")


def format_utc_offset(dt):
    offset = dt.utcoffset() or timedelta(0)
    total_minutes = int(offset.total_seconds() // 60)
    sign = "+" if total_minutes >= 0 else "-"
    hours, mins = divmod(abs(total_minutes), 60)
    return f"UTC{sign}{hours:02d}:{mins:02d}"


def time_difference(source_dt, other_dt):
    minutes = int((other_dt.utcoffset() - source_dt.utcoffset()).total_seconds() // 60)
    if minutes == 0:
        return "Same time"
    hours, mins = divmod(abs(minutes), 60)
    direction = "ahead" if minutes > 0 else "behind"
    return f"{hours}h {mins:02d}m {direction}"


def day_shift_label(source_dt, other_dt):
    delta_days = (other_dt.date() - source_dt.date()).days
    if delta_days == 0:
        return "Same day"
    if delta_days > 0:
        return f"+{delta_days} day" if delta_days == 1 else f"+{delta_days} days"
    return f"{delta_days} day" if delta_days == -1 else f"{delta_days} days"


def is_working_hour(dt, work_start, work_end):
    return work_start <= dt.time() <= work_end


def is_shoulder_hour(dt, work_start, work_end):
    early_start = (datetime.combine(date.today(), work_start) - timedelta(hours=2)).time()
    late_end = (datetime.combine(date.today(), work_end) + timedelta(hours=2)).time()
    return early_start <= dt.time() < work_start or work_end < dt.time() <= late_end


def daypart_badge(dt):
    hr = dt.hour
    if 5 <= hr < 12:
        return ("Morning", ":material/wb_sunny:", "yellow")
    if 12 <= hr < 17:
        return ("Afternoon", ":material/light_mode:", "blue")
    if 17 <= hr < 21:
        return ("Evening", ":material/wb_twilight:", "orange")
    return ("Night", ":material/bedtime:", "violet")


def style_status_cell(val):
    if val == "In hours":
        return "background-color: #DCFCE7; color: #166534; font-weight: 600;"
    if val == "Off hours":
        return "background-color: #FFEDD5; color: #9A3412; font-weight: 600;"
    return ""


def style_shift_cell(val):
    if val == "Same day":
        return "background-color: #EFF6FF; color: #1D4ED8;"
    return "background-color: #F3E8FF; color: #6D28D9; font-weight: 600;"


def make_pdf(title, subtitle, rows):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 18)
    safe_title = title.encode("latin-1", "replace").decode("latin-1")
    pdf.multi_cell(0, 10, safe_title, new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", size=10)
    pdf.set_text_color(90, 100, 115)
    safe_sub = subtitle.encode("latin-1", "replace").decode("latin-1")
    pdf.multi_cell(0, 6, safe_sub, new_x="LMARGIN", new_y="NEXT")
    pdf.set_text_color(15, 23, 42)
    pdf.ln(5)

    headings_style = FontFace(
        emphasis="BOLD",
        color=(255, 255, 255),
        fill_color=(79, 70, 229),
    )
    with pdf.table(
        col_widths=(26, 22, 16, 14, 22),
        headings_style=headings_style,
        cell_fill_color=(244, 247, 255),
        cell_fill_mode="ROWS",
    ) as table:
        header = table.row()
        for name in rows[0]:
            header.cell(name)
        for item in rows:
            line = table.row()
            for value in item.values():
                line.cell(ascii_clean(str(value)))
    return bytes(pdf.output())


def make_ics(title, start_dt, end_dt, summary_lines):
    utc_start = start_dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    utc_end = end_dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    utc_now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    description = "\\n".join(ascii_clean(line) for line in summary_lines)
    safe_summary = ascii_clean(title) or "Team Meeting"
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Time Zone Meeting Planner//EN",
        "BEGIN:VEVENT",
        f"UID:{utc_start}-tzplanner@local",
        f"DTSTAMP:{utc_now}",
        f"DTSTART:{utc_start}",
        f"DTEND:{utc_end}",
        f"SUMMARY:{safe_summary}",
        f"DESCRIPTION:{description}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(lines).encode("utf-8")


def init_state():
    defaults = {
        "meeting_name": "Global Team Sync",
        "source_country": "India 🇮🇳",
        "participant_countries": ["UK 🇬🇧", "USA 🇺🇸 (New York)"],
        "meeting_date": date.today() + timedelta(days=2),
        "meeting_time": time(15, 0),
        "duration_label": "1h",
        "work_hours": (time(9, 0), time(18, 0)),
        "clock_format": "12-hour",
        "sort_order": "Selected order",
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def apply_preset(preset_name):
    preset = PRESETS[preset_name]
    st.session_state.source_country = preset["source"]
    st.session_state.participant_countries = list(preset["participants"])


def on_source_change():
    src = st.session_state.source_country
    st.session_state.participant_countries = [
        c for c in st.session_state.participant_countries if c != src
    ]


def apply_slot(slot_time):
    st.session_state.meeting_time = slot_time


st.set_page_config(
    page_title="Time Zone Meeting Planner",
    page_icon="🌍",
    layout="wide",
    initial_sidebar_state="expanded",
)
init_state()

# Colorful Header
st.header("🌍 Time Zone Meeting Planner", divider="rainbow")
st.caption("Coordinate global meetings with instant local times, colorful overlap heatmaps, and one-click exports.")

# Sidebar Controls
with st.sidebar:
    st.header("Meeting Setup", divider="blue")

    st.caption("Quick regional presets")
    preset_cols = st.columns(3)
    for idx, preset_name in enumerate(PRESETS):
        preset_cols[idx].button(
            preset_name.split(" ")[0],
            help=f"Load {preset_name}",
            width="stretch",
            on_click=apply_preset,
            args=(preset_name,),
        )

    meeting_name = st.text_input(
        "Meeting title",
        key="meeting_name",
        placeholder="e.g. Q1 Product Review",
    )

    source = st.selectbox(
        "Host country (your time)",
        list(TIMEZONES),
        key="source_country",
        on_change=on_source_change,
    )

    available_participants = [c for c in TIMEZONES if c != source]
    participants = st.multiselect(
        "Participants' countries",
        available_participants,
        key="participant_countries",
    )

    st.header("Schedule & Preferences", divider="violet")

    date_col, time_col = st.columns(2)
    with date_col:
        meeting_date = st.date_input(
            "Date",
            key="meeting_date",
            format="DD-MM-YYYY",
        )
    with time_col:
        meeting_time = st.time_input(
            "Start time",
            key="meeting_time",
            step=900,
        )

    duration_label = st.segmented_control(
        "Duration",
        list(DURATION_OPTIONS),
        key="duration_label",
        width="stretch",
    )
    if not duration_label:
        duration_label = "1h"

    work_start, work_end = st.slider(
        "Working hours window",
        min_value=time(6, 0),
        max_value=time(22, 0),
        step=timedelta(minutes=30),
        format="HH:mm",
        key="work_hours",
    )

    clock_format = st.segmented_control(
        "Clock format",
        ["12-hour", "24-hour"],
        key="clock_format",
        width="stretch",
    )
    if not clock_format:
        clock_format = "12-hour"

    sort_order = st.selectbox(
        "Sort countries by",
        ["Selected order", "Earliest local time", "Offset from host"],
        key="sort_order",
    )

if not meeting_name.strip():
    st.warning("Enter a meeting title in the sidebar to view converted local times.")
    st.stop()

if not participants:
    st.info("Select at least one participant country in the sidebar.")
    st.stop()

# Calculations
duration_mins = DURATION_OPTIONS[duration_label]
source_dt = datetime.combine(meeting_date, meeting_time, ZoneInfo(TIMEZONES[source]))
end_source_dt = source_dt + timedelta(minutes=duration_mins)

countries = [source] + participants
local_starts = {c: source_dt.astimezone(ZoneInfo(TIMEZONES[c])) for c in countries}
local_ends = {c: end_source_dt.astimezone(ZoneInfo(TIMEZONES[c])) for c in countries}

if sort_order == "Earliest local time":
    ordered_countries = sorted(countries, key=lambda c: local_starts[c].replace(tzinfo=None))
elif sort_order == "Offset from host":
    ordered_countries = sorted(
        countries,
        key=lambda c: (local_starts[c].utcoffset() - source_dt.utcoffset()),
        reverse=True,
    )
else:
    ordered_countries = countries

in_work_count = sum(
    1
    for c in countries
    if is_working_hour(local_starts[c], work_start, work_end)
    and is_working_hour(local_ends[c], work_start, work_end)
)

# Find 30-min slots on the chosen day where both start and end fall in working hours
good_slot_times = []
for step in range(48):
    slot_t = time(step // 2, 30 * (step % 2))
    slot_start = datetime.combine(meeting_date, slot_t, source_dt.tzinfo)
    slot_end = slot_start + timedelta(minutes=duration_mins)
    if all(
        is_working_hour(slot_start.astimezone(ZoneInfo(TIMEZONES[c])), work_start, work_end)
        and is_working_hour(slot_end.astimezone(ZoneInfo(TIMEZONES[c])), work_start, work_end)
        for c in countries
    ):
        good_slot_times.append(slot_t)

# Colorful Meeting Banner & Context Badges
title_row = st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center")
with title_row:
    st.subheader(f":blue[{meeting_name}]")
    badge_strip = st.container(horizontal=True)
    with badge_strip:
        st.badge(f"Host: {source}", icon=":material/home:", color="blue")
        st.badge(f"{duration_mins} min", icon=":material/timer:", color="violet")
        st.badge(f"Work: {work_start.strftime('%H:%M')}-{work_end.strftime('%H:%M')}", icon=":material/work:", color="green")

# Top KPI Summary Strip
kpi1, kpi2, kpi3, kpi4 = st.columns(4)
kpi1.metric(
    "Host Window",
    f"{format_clock(source_dt, clock_format)} - {format_clock(end_source_dt, clock_format)}",
    delta=source_dt.strftime("%a, %d %b %Y"),
    delta_color="blue",
    border=True,
    icon=":material/event:",
)
kpi2.metric(
    "Time Zones",
    len(countries),
    delta=f"{len(participants)} remote + host",
    delta_color="violet",
    border=True,
    icon=":material/public:",
)
outside_count = len(countries) - in_work_count
kpi3.metric(
    "Working Hours Fit",
    f"{in_work_count} / {len(countries)}",
    delta="All participants fit" if outside_count == 0 else f"{outside_count} outside window",
    delta_color="green" if outside_count == 0 else "orange",
    border=True,
    icon=":material/schedule:",
)
kpi4.metric(
    "Overlap Slots",
    len(good_slot_times),
    delta="30-min slots ready" if good_slot_times else "No full overlap",
    delta_color="green" if good_slot_times else "red",
    border=True,
    icon=":material/auto_awesome:",
)

# Main Workspace Tabs
tab_cards, tab_timeline, tab_export = st.tabs(
    [
        ":material/grid_view: Local Time Cards",
        ":material/bar_chart: 24-Hour Overlap & Slots",
        ":material/table_view: Comparison & Export",
    ]
)

with tab_cards:
    columns = st.columns(3)
    for index, country in enumerate(ordered_countries):
        local_s = local_starts[country]
        local_e = local_ends[country]
        fits = is_working_hour(local_s, work_start, work_end) and is_working_hour(
            local_e, work_start, work_end
        )
        shoulder = (not fits) and is_shoulder_hour(local_s, work_start, work_end)
        shift = day_shift_label(source_dt, local_s)
        dp_label, dp_icon, dp_color = daypart_badge(local_s)

        with columns[index % 3].container(border=True):
            top_row = st.container(horizontal=True, horizontal_alignment="distribute")
            with top_row:
                st.markdown(f"**{country}**")
                if country == source:
                    st.badge("Host", icon=":material/home:", color="blue")
                elif shift != "Same day":
                    st.badge(shift, color="violet")
                else:
                    st.badge("Same day", color="gray")

            time_str = f"{format_clock(local_s, clock_format)} - {format_clock(local_e, clock_format)}"
            if fits:
                st.markdown(f"### :green[{time_str}]")
            elif shoulder:
                st.markdown(f"### :orange[{time_str}]")
            else:
                st.markdown(f"### :red[{time_str}]")

            st.caption(
                f"{local_s.strftime('%A, %d %b %Y')}  |  {format_utc_offset(local_s)}  |  "
                + ("Your local time" if country == source else time_difference(source_dt, local_s))
            )

            badge_row = st.container(horizontal=True)
            with badge_row:
                st.badge(dp_label, icon=dp_icon, color=dp_color)
                if fits:
                    st.badge("Working hours", icon=":material/check_circle:", color="green")
                elif shoulder:
                    st.badge("Flexible hour", icon=":material/schedule:", color="orange")
                else:
                    st.badge("Off hours", icon=":material/warning:", color="red")

with tab_timeline:
    st.caption(
        f"Each row maps 24 hours on {meeting_date.strftime('%d %b %Y')} onto {source}'s clock. "
        "Indigo marks your selected hour, green marks working hours, amber marks flexible shoulder hours, and slate marks off hours."
    )

    selected_hour = source_dt.hour
    timeline_records = []
    coverage_records = []

    for hour in range(24):
        host_hr = datetime.combine(meeting_date, time(hour, 0), source_dt.tzinfo)
        in_work_total = 0
        for country in ordered_countries:
            tz = ZoneInfo(TIMEZONES[country])
            clean_country = ascii_clean(country)
            local_hr = host_hr.astimezone(tz)
            in_work = is_working_hour(local_hr, work_start, work_end)
            shoulder = is_shoulder_hour(local_hr, work_start, work_end)
            if in_work:
                in_work_total += 1

            if hour == selected_hour:
                status = "Selected hour"
            elif in_work:
                status = "Working hours"
            elif shoulder:
                status = "Flexible hours"
            else:
                status = "Off hours"

            timeline_records.append(
                {
                    "Country": clean_country,
                    "HostHour": hour,
                    "HostLabel": format_clock(host_hr, clock_format),
                    "LocalTime": f"{format_clock(local_hr, clock_format)} ({local_hr.strftime('%d %b')})",
                    "Status": status,
                }
            )
        coverage_records.append(
            {
                "HostHour": hour,
                "HostLabel": format_clock(host_hr, clock_format),
                "InWorkCount": in_work_total,
                "Share": round(100 * in_work_total / len(ordered_countries)),
            }
        )

    df_timeline = pd.DataFrame(timeline_records)
    df_coverage = pd.DataFrame(coverage_records)

    heatmap = (
        alt.Chart(df_timeline)
        .mark_rect(cornerRadius=5, stroke="#FFFFFF", strokeWidth=2)
        .encode(
            x=alt.X(
                "HostHour:O",
                title=f"Hour in {ascii_clean(source)}",
                axis=alt.Axis(labelAngle=0),
            ),
            y=alt.Y(
                "Country:N",
                sort=[ascii_clean(c) for c in ordered_countries],
                title=None,
            ),
            color=alt.Color(
                "Status:N",
                scale=alt.Scale(
                    domain=["Selected hour", "Working hours", "Flexible hours", "Off hours"],
                    range=["#4F46E5", "#10B981", "#F59E0B", "#CBD5E1"],
                ),
                legend=alt.Legend(orient="top", title=None),
            ),
            tooltip=[
                alt.Tooltip("Country:N", title="Country"),
                alt.Tooltip("HostLabel:N", title="Host time"),
                alt.Tooltip("LocalTime:N", title="Local time"),
                alt.Tooltip("Status:N", title="Availability"),
            ],
        )
        .properties(height=max(200, 48 * len(ordered_countries)))
    )

    coverage_chart = (
        alt.Chart(df_coverage)
        .mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4)
        .encode(
            x=alt.X(
                "HostHour:O",
                title=f"Team Coverage by Hour ({ascii_clean(source)})",
                axis=alt.Axis(labelAngle=0),
            ),
            y=alt.Y("InWorkCount:Q", title="Countries in work hours", scale=alt.Scale(domain=[0, len(ordered_countries)])),
            color=alt.Color(
                "InWorkCount:Q",
                scale=alt.Scale(range=["#F97316", "#FACC15", "#10B981"]),
                legend=None,
            ),
            tooltip=[
                alt.Tooltip("HostLabel:N", title="Host time"),
                alt.Tooltip("InWorkCount:Q", title="In working hours"),
                alt.Tooltip("Share:Q", title="Coverage %"),
            ],
        )
        .properties(height=150)
    )

    st.altair_chart(heatmap, width="stretch")
    st.altair_chart(coverage_chart, width="stretch")

    st.divider()
    st.subheader(
        f":green[Suggested Overlap Slots] ({work_start.strftime('%H:%M')} - {work_end.strftime('%H:%M')} for everyone)"
    )

    if good_slot_times:
        slot_map = {
            format_clock(datetime.combine(meeting_date, t), clock_format): t
            for t in good_slot_times
        }
        chosen_label = st.pills(
            f"Click a slot (in {source} time) to jump directly to it:",
            list(slot_map),
            selection_mode="single",
        )
        if chosen_label:
            st.button(
                f"Apply {chosen_label} as meeting start time",
                type="primary",
                icon=":material/check:",
                on_click=apply_slot,
                args=(slot_map[chosen_label],),
            )
    else:
        st.warning(
            "No single time on this date falls within working hours for every selected country. "
            "Try adjusting the working hours slider or splitting into regional sessions."
        )

with tab_export:
    rows = []
    pdf_rows = []
    summary_lines = [
        f"Meeting: {meeting_name}",
        f"Date: {meeting_date.strftime('%A, %d %B %Y')} ({duration_mins} min)",
        "-" * 42,
    ]
    for country in ordered_countries:
        local_s = local_starts[country]
        local_e = local_ends[country]
        fits = is_working_hour(local_s, work_start, work_end) and is_working_hour(
            local_e, work_start, work_end
        )
        status_text = "Working hours" if fits else "Outside hours"
        time_window = f"{format_clock(local_s, clock_format)} - {format_clock(local_e, clock_format)}"
        date_str = local_s.strftime("%d-%m-%Y")
        diff_str = "Host" if country == source else time_difference(source_dt, local_s)

        rows.append(
            {
                "Status": "In hours" if fits else "Off hours",
                "Country": country,
                "Local Time": time_window,
                "Date": date_str,
                "Day Shift": day_shift_label(source_dt, local_s),
                "UTC": format_utc_offset(local_s),
                "Difference": diff_str,
            }
        )
        pdf_rows.append(
            {
                "Country": country,
                "Time": time_window,
                "Date": date_str,
                "Status": status_text,
                "Difference": diff_str,
            }
        )
        summary_lines.append(
            f"{country}: {time_window} ({local_s.strftime('%d %b')}, {diff_str}) - {status_text}"
        )

    df_comparison = pd.DataFrame(rows)
    styled_df = (
        df_comparison.style
        .map(style_status_cell, subset=["Status"])
        .map(style_shift_cell, subset=["Day Shift"])
    )

    st.dataframe(
        styled_df,
        hide_index=True,
        width="stretch",
        column_config={
            "Status": st.column_config.TextColumn("Fit", width="small"),
            "Country": st.column_config.TextColumn("Country", width="medium"),
            "Local Time": st.column_config.TextColumn("Local Window", width="medium"),
        },
    )

    export_bar = st.container(horizontal=True)
    with export_bar:
        st.download_button(
            "Download Schedule (.pdf)",
            data=make_pdf(
                meeting_name,
                f"{meeting_date.strftime('%d %B %Y')} | {duration_mins} min | Host: {ascii_clean(source)}",
                pdf_rows,
            ),
            file_name="meeting_schedule.pdf",
            mime="application/pdf",
            type="primary",
            icon=":material/picture_as_pdf:",
        )
        st.download_button(
            "Download Calendar Invite (.ics)",
            data=make_ics(meeting_name, source_dt, end_source_dt, summary_lines),
            file_name="meeting_invite.ics",
            mime="text/calendar",
            icon=":material/calendar_add_on:",
        )

    with st.expander("Copy-ready summary for Slack, Teams, or Email"):
        st.code("\n".join(summary_lines), language=None)

st.divider()
st.caption("Built in pure Python with Streamlit, Altair, Pandas, and FPDF2 — zero HTML.")
