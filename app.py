import streamlit as st

st.set_page_config(
    page_title="Планировщик подготовки к сессии",
    layout="wide",
)

PRIO_LABELS = {1: "Высокий", 2: "Средний", 3: "Низкий"}
DEFAULT_HOURS_BY_PRIO = {1: 2.5, 2: 2.0, 3: 1.5}


def init_state():
    if "screen" not in st.session_state:
        st.session_state.screen = 1
    if "days" not in st.session_state:
        st.session_state.days = 2
    if "hours_per_day" not in st.session_state:
        st.session_state.hours_per_day = 3.0
    if "subjects" not in st.session_state:
        st.session_state.subjects = [
            {
                "id": 1,
                "name": "Математика",
                "included": True,
                "topics": [
                    {"num": 1, "prio": 1, "hours": 2.5, "custom": False, "done": False},
                    {"num": 2, "prio": 2, "hours": 2.0, "custom": False, "done": False},
                ],
            },
            {
                "id": 2,
                "name": "Физика",
                "included": True,
                "topics": [
                    {"num": 1, "prio": 1, "hours": 2.5, "custom": False, "done": False},
                    {"num": 2, "prio": 2, "hours": 2.0, "custom": False, "done": False},
                    {"num": 3, "prio": 3, "hours": 1.5, "custom": False, "done": False},
                ],
            },
        ]
    if "active_subj_id" not in st.session_state:
        st.session_state.active_subj_id = 1
    if "adding_new" not in st.session_state:
        st.session_state.adding_new = False
    if "new_subj_name" not in st.session_state:
        st.session_state.new_subj_name = ""
    if "new_subj_count" not in st.session_state:
        st.session_state.new_subj_count = 3
    if "new_subj_topics" not in st.session_state:
        st.session_state.new_subj_topics = [
            {"num": 1, "prio": 2, "hours": 2.0, "custom": False, "done": False},
            {"num": 2, "prio": 2, "hours": 2.0, "custom": False, "done": False},
            {"num": 3, "prio": 2, "hours": 2.0, "custom": False, "done": False},
        ]
    if "chat_open" not in st.session_state:
        st.session_state.chat_open = False
    if "chat_messages" not in st.session_state:
        st.session_state.chat_messages = []
    if "plan_summary" not in st.session_state:
        st.session_state.plan_summary = None


def get_active_subject():
    for s in st.session_state.subjects:
        if s["id"] == st.session_state.active_subj_id:
            return s
    return st.session_state.subjects[0] if st.session_state.subjects else None


def resize_topics(topics, new_count):
    new_count = max(1, min(40, int(new_count)))
    res = []
    for i in range(1, new_count + 1):
        found = next((t for t in topics if t["num"] == i), None)
        if found:
            res.append(found)
        else:
            res.append(
                {
                    "num": i,
                    "prio": 2,
                    "hours": DEFAULT_HOURS_BY_PRIO[2],
                    "custom": False,
                    "done": False,
                }
            )
    return res


def compute_plan():
    days = max(1, int(st.session_state.days))
    hours_per_day = max(0.5, float(st.session_state.hours_per_day))
    included_subjects = [s for s in st.session_state.subjects if s.get("included", True)]

    remaining = []
    for s in included_subjects:
        for t in s["topics"]:
            if not t.get("done", False):
                remaining.append(
                    {
                        "subj_id": s["id"],
                        "subj_name": s["name"],
                        "topic_num": t["num"],
                        "prio": t["prio"],
                        "hours": float(t["hours"]),
                    }
                )

    remaining.sort(key=lambda x: (x["prio"], x["subj_name"], x["topic_num"]))

    if not remaining:
        st.session_state.plan_summary = {
            "status": "Выполнено",
            "has_deficit": False,
            "days_data": [],
        }
        return

    buckets = [{"day": d + 1, "items": [], "used": 0.0} for d in range(days)]

    idx = 0
    for d in range(days):
        while idx < len(remaining) and buckets[d]["used"] + remaining[idx]["hours"] <= hours_per_day + 1e-9:
            buckets[d]["items"].append(remaining[idx])
            buckets[d]["used"] = round(buckets[d]["used"] + remaining[idx]["hours"], 2)
            idx += 1

    while idx < len(remaining):
        target = min(buckets, key=lambda b: b["used"])
        target["items"].append(remaining[idx])
        target["used"] = round(target["used"] + remaining[idx]["hours"], 2)
        idx += 1

    has_deficit = any(b["used"] > hours_per_day + 1e-9 for b in buckets)
    status = "Дефицит" if has_deficit else "Хватает времени"

    days_data = []
    for b in buckets:
        deficit = round(b["used"] - hours_per_day, 1)
        days_data.append(
            {
                "day": b["day"],
                "used": b["used"],
                "deficit": deficit if deficit > 0 else 0.0,
                "items": b["items"],
            }
        )

    st.session_state.plan_summary = {
        "status": status,
        "has_deficit": has_deficit,
        "days_data": days_data,
    }


def generate_ai_reply(user_text: str) -> str:
    summary = st.session_state.plan_summary
    if not summary:
        return "Сначала составь план, чтобы я видел твои темы и часы."

    def_days = [d for d in summary["days_data"] if d["deficit"] > 0]
    if def_days:
        first_item = def_days[0]["items"][0] if def_days[0]["items"] else None
        if first_item:
            return (
                f"Сократи тему «{first_item['subj_name']} — тема {first_item['topic_num']}» "
                f"(сейчас ~{first_item['hours']} ч) или перенеси часть объёма на свободное окно."
            )
        return "Сократи длительность одной из тем или добавь свободное время в график."

    if summary["status"] == "Выполнено":
        return "Все темы отмечены выполненными — можно спокойно повторить ключевые моменты."

    return "По текущему плану дефицита часов нет. Начни с тем высокого приоритета и оставь запас на повторение."


def render_ai_popup():
    st.markdown("---")
    top_l, top_r = st.columns([8, 1])
    with top_l:
        st.subheader("Чат с ИИ")
    with top_r:
        if st.button("✕", key="close_ai_chat"):
            st.session_state.chat_open = False
            st.rerun()

    if not st.session_state.chat_messages:
        st.info("Задай вопрос по текущему плану — например, как закрыть дефицит часов.")
    else:
        for msg in st.session_state.chat_messages:
            role = "user" if msg["role"] == "user" else "assistant"
            with st.chat_message(role):
                st.write(msg["text"])

    prompt = st.chat_input("Написать ИИ...")
    if prompt:
        reply = generate_ai_reply(prompt)
        st.session_state.chat_messages.append({"role": "user", "text": prompt})
        st.session_state.chat_messages.append({"role": "ai", "text": reply})
        st.rerun()


def render_screen_1():
    st.title("Планировщик подготовки к сессии")
    st.caption("Экран 1. Ввод параметров, выбор предмета и настройка тем")

    c1, c2 = st.columns(2)
    with c1:
        st.session_state.days = st.number_input(
            "Дней до экзамена",
            min_value=1,
            max_value=365,
            value=int(st.session_state.days),
            step=1,
        )
    with c2:
        st.session_state.hours_per_day = st.number_input(
            "Часов на учёбу в день",
            min_value=0.5,
            max_value=24.0,
            value=float(st.session_state.hours_per_day),
            step=0.5,
        )

    st.markdown("### Выбор предмета")
    pop_col, add_col = st.columns([3, 1])

    with pop_col:
        with st.popover("Предмет (выбор из базы)", use_container_width=True):
            for s in st.session_state.subjects:
                row_l, row_r = st.columns([3, 1])
                mark = "✓ " if (not st.session_state.adding_new and s["id"] == st.session_state.active_subj_id) else ""
                with row_l:
                    s["included"] = st.checkbox(
                        f"{mark}{s['name']} ({len(s['topics'])} тем)",
                        value=s.get("included", True),
                        key=f"inc_{s['id']}",
                    )
                with row_r:
                    if st.button("Выбрать", key=f"sel_{s['id']}"):
                        st.session_state.adding_new = False
                        st.session_state.active_subj_id = s["id"]
                        st.rerun()

    with add_col:
        if st.button("+ Добавить предмет", use_container_width=True):
            st.session_state.adding_new = True
            st.session_state.new_subj_name = ""
            st.session_state.new_subj_count = 3
            st.session_state.new_subj_topics = [
                {"num": 1, "prio": 2, "hours": 2.0, "custom": False, "done": False},
                {"num": 2, "prio": 2, "hours": 2.0, "custom": False, "done": False},
                {"num": 3, "prio": 2, "hours": 2.0, "custom": False, "done": False},
            ]
            st.rerun()

    # Отдельное окно выбранного или нового предмета
    with st.container(border=True):
        if st.session_state.adding_new:
            st.session_state.new_subj_name = st.text_input(
                "Название нового предмета",
                value=st.session_state.new_subj_name,
                placeholder="Например: История",
            )
            current_title = st.session_state.new_subj_name.strip() or "Новый предмет"
            st.markdown(f"#### Предмет: {current_title}")

            count_val = st.number_input(
                "Кол-во тем",
                min_value=1,
                max_value=40,
                value=int(st.session_state.new_subj_count),
                step=1,
                key="new_count_input",
            )
            st.session_state.new_subj_count = int(count_val)
            st.session_state.new_subj_topics = resize_topics(
                st.session_state.new_subj_topics, st.session_state.new_subj_count
            )

            for t in st.session_state.new_subj_topics:
                t_col1, t_col2, t_col3 = st.columns([2, 3, 2])
                with t_col1:
                    st.write(f"**Тема {t['num']}**")
                with t_col2:
                    new_prio = st.selectbox(
                        "Приоритет",
                        options=[1, 2, 3],
                        format_func=lambda x: PRIO_LABELS[x],
                        index=[1, 2, 3].index(t["prio"]),
                        key=f"new_prio_{t['num']}",
                        label_visibility="collapsed",
                    )
                    if new_prio != t["prio"]:
                        t["prio"] = new_prio
                        if not t["custom"]:
                            t["hours"] = DEFAULT_HOURS_BY_PRIO[new_prio]
                        st.rerun()
                with t_col3:
                    new_hrs = st.number_input(
                        "Примерно ч",
                        min_value=0.5,
                        max_value=24.0,
                        value=float(t["hours"]),
                        step=0.5,
                        key=f"new_hrs_{t['num']}",
                        label_visibility="collapsed",
                    )
                    if float(new_hrs) != float(t["hours"]):
                        t["hours"] = float(new_hrs)
                        t["custom"] = True

            if st.button("Сохранить предмет в базу"):
                clean_name = st.session_state.new_subj_name.strip()
                if not clean_name:
                    st.warning("Введите название предмета.")
                else:
                    new_id = max([x["id"] for x in st.session_state.subjects], default=0) + 1
                    st.session_state.subjects.append(
                        {
                            "id": new_id,
                            "name": clean_name,
                            "included": True,
                            "topics": [dict(x) for x in st.session_state.new_subj_topics],
                        }
                    )
                    st.session_state.active_subj_id = new_id
                    st.session_state.adding_new = False
                    st.success(f"Предмет «{clean_name}» сохранён.")
                    st.rerun()
        else:
            subj = get_active_subject()
            if subj:
                st.markdown(f"#### Предмет: {subj['name']}")
                count_val = st.number_input(
                    "Кол-во тем",
                    min_value=1,
                    max_value=40,
                    value=int(len(subj["topics"])),
                    step=1,
                    key=f"count_{subj['id']}",
                )
                if int(count_val) != len(subj["topics"]):
                    subj["topics"] = resize_topics(subj["topics"], int(count_val))
                    st.rerun()

                for t in subj["topics"]:
                    t_col1, t_col2, t_col3 = st.columns([2, 3, 2])
                    with t_col1:
                        st.write(f"**Тема {t['num']}**")
                    with t_col2:
                        new_prio = st.selectbox(
                            "Приоритет",
                            options=[1, 2, 3],
                            format_func=lambda x: PRIO_LABELS[x],
                            index=[1, 2, 3].index(t["prio"]),
                            key=f"prio_{subj['id']}_{t['num']}",
                            label_visibility="collapsed",
                        )
                        if new_prio != t["prio"]:
                            t["prio"] = new_prio
                            if not t["custom"]:
                                t["hours"] = DEFAULT_HOURS_BY_PRIO[new_prio]
                            st.rerun()
                    with t_col3:
                        new_hrs = st.number_input(
                            "Примерно ч",
                            min_value=0.5,
                            max_value=24.0,
                            value=float(t["hours"]),
                            step=0.5,
                            key=f"hrs_{subj['id']}_{t['num']}",
                            label_visibility="collapsed",
                        )
                        if float(new_hrs) != float(t["hours"]):
                            t["hours"] = float(new_hrs)
                            t["custom"] = True

    st.markdown("---")
    if st.button("Составить план", type="primary", use_container_width=True):
        compute_plan()
        st.session_state.screen = 2
        st.rerun()


def render_screen_2():
    st.title("План по дням")
    st.caption("Экран 2. Распределение тем, контроль дефицита и пересчёт")

    b_col1, b_col2, b_col3 = st.columns([2, 2, 2])
    with b_col1:
        if st.button("Назад к предметам", use_container_width=True):
            st.session_state.screen = 1
            st.session_state.chat_open = False
            st.rerun()
    with b_col2:
        if st.button("Пересчитать", type="primary", use_container_width=True):
            compute_plan()
            st.rerun()
    with b_col3:
        if st.button("Спросить ИИ", use_container_width=True):
            st.session_state.chat_open = True
            st.rerun()

    if st.session_state.plan_summary is None:
        compute_plan()

    summary = st.session_state.plan_summary
    status = summary["status"]

    if status == "Дефицит":
        st.warning(f"Статус: {status}")
    elif status == "Выполнено":
        st.success(f"Статус: {status}")
    else:
        st.success(f"Статус: {status}")

    for d in summary["days_data"]:
        deficit_suffix = f" (дефицит времени {d['deficit']} час)" if d["deficit"] > 0 else ""
        with st.container(border=True):
            st.markdown(f"**День {d['day']}:**{deficit_suffix}")
            for item in d["items"]:
                subj = next((s for s in st.session_state.subjects if s["id"] == item["subj_id"]), None)
                topic = next((t for t in subj["topics"] if t["num"] == item["topic_num"]), None) if subj else None
                current_done = bool(topic.get("done", False)) if topic else False

                checked = st.checkbox(
                    f"{item['subj_name']} — тема {item['topic_num']} ({PRIO_LABELS[item['prio']]}, ~{item['hours']} ч)",
                    value=current_done,
                    key=f"done_{item['subj_id']}_{item['topic_num']}_d{d['day']}",
                )
                if topic is not None and checked != current_done:
                    topic["done"] = checked

    if st.session_state.chat_open:
        render_ai_popup()


init_state()
if st.session_state.screen == 1:
    render_screen_1()
else:
    render_screen_2()
