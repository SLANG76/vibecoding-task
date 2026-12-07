import json
import streamlit as st
from google import genai
from google.genai import types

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
        st.session_state.subjects = []
    if "active_subj_id" not in st.session_state:
        st.session_state.active_subj_id = None
    if "creating_subject_mode" not in st.session_state:
        st.session_state.creating_subject_mode = False
    if "draft_subject_title" not in st.session_state:
        st.session_state.draft_subject_title = ""
    if "chat_open" not in st.session_state:
        st.session_state.chat_open = False
    if "chat_messages" not in st.session_state:
        st.session_state.chat_messages = []
    if "plan_summary" not in st.session_state:
        st.session_state.plan_summary = None


def get_active_subject():
    if st.session_state.active_subj_id is None:
        return None
    for s in st.session_state.subjects:
        if s["id"] == st.session_state.active_subj_id:
            return s
    return None


def delete_subject(subj_id):
    st.session_state.subjects = [s for s in st.session_state.subjects if s["id"] != subj_id]
    if st.session_state.active_subj_id == subj_id:
        if st.session_state.subjects:
            st.session_state.active_subj_id = st.session_state.subjects[0]["id"]
        else:
            st.session_state.active_subj_id = None


def build_topic_rows(existing_topics, target_count):
    target_count = max(1, min(50, int(target_count)))
    rows = []
    for num in range(1, target_count + 1):
        old = next((t for t in existing_topics if t["num"] == num), None)
        if old is not None:
            rows.append(dict(old))
        else:
            rows.append(
                {
                    "num": num,
                    "prio": 2,
                    "hours": DEFAULT_HOURS_BY_PRIO[2],
                    "custom": False,
                    "done": False,
                }
            )
    return rows


def compute_plan():
    days = max(1, int(st.session_state.days))
    hours_per_day = max(0.5, float(st.session_state.hours_per_day))

    remaining = []
    for s in st.session_state.subjects:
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


def build_context_for_ai() -> str:
    context_payload = {
        "days_until_exam": st.session_state.days,
        "hours_per_day": st.session_state.hours_per_day,
        "subjects": [
            {
                "name": s["name"],
                "topics": [
                    {
                        "topic_num": t["num"],
                        "priority": PRIO_LABELS[t["prio"]],
                        "estimated_hours": t["hours"],
                        "done": t["done"],
                    }
                    for t in s["topics"]
                ],
            }
            for s in st.session_state.subjects
        ],
        "current_plan": st.session_state.plan_summary,
    }
    return json.dumps(context_payload, ensure_ascii=False, indent=2)


def generate_ai_reply(user_text: str) -> str:
    api_key = st.secrets.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return (
            "Не найден GEMINI_API_KEY в Secrets Streamlit. "
            "Добавь ключ в Settings → Secrets в формате: GEMINI_API_KEY = \"твой_ключ\"."
        )

    system_instruction = (
        "Ты помощник студента в планировщике подготовки к экзаменационной сессии. "
        "У тебя есть актуальные данные пользователя (дни до экзамена, часы в день, предметы, темы, "
        "приоритеты, выполненные темы и текущий план по дням). "
        "Правила ответа:\n"
        "1. Отвечай кратко, конкретно и по делу на русском языке (2–4 предложения).\n"
        "2. Опирайся на реальные предметы, темы и часы из контекста.\n"
        "3. Не дублируй в ответе номер дня, если пользователь уже указал этот день в своём вопросе.\n"
        "4. Предлагай практические варианты (сократить часы конкретной темы, увеличить часы в день, "
        "уплотнить пустые дни, пересмотреть приоритеты), но не утверждай, что ты сам изменил расписание.\n\n"
        f"Актуальные данные из базы:\n{build_context_for_ai()}"
    )

    contents = []
    for msg in st.session_state.chat_messages:
        role = "user" if msg["role"] == "user" else "model"
        contents.append(types.Content(role=role, parts=[types.Part.from_text(text=msg["text"])]))
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))

    try:
        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.4,
            ),
        )
        return response.text.strip() if response.text else "Не удалось получить ответ от модели."
    except Exception as e:
        return f"Ошибка при обращении к ИИ: {e}"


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
        st.info("Задай любой вопрос по текущему плану — ИИ видит твои предметы, темы и расписание.")
    else:
        for msg in st.session_state.chat_messages:
            role = "user" if msg["role"] == "user" else "assistant"
            with st.chat_message(role):
                st.write(msg["text"])

    prompt = st.chat_input("Написать ИИ...")
    if prompt:
        with st.spinner("ИИ анализирует твой план..."):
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

    active_subj = get_active_subject()
    popup_label = active_subj["name"] if active_subj else "Не выбрано"

    st.markdown("### Предметы")
    col_pop, col_add = st.columns([3, 1])

    with col_pop:
        with st.popover(f"Предметы: {popup_label}", use_container_width=True):
            if not st.session_state.subjects:
                st.write("Предметов пока нет. Нажми «+ Добавить предмет».")
            else:
                for subj in st.session_state.subjects:
                    item_l, item_r = st.columns([5, 1])
                    with item_l:
                        if st.button(
                            f"{subj['name']} ({len(subj['topics'])} тем)",
                            key=f"select_subj_btn_{subj['id']}",
                            use_container_width=True,
                        ):
                            st.session_state.active_subj_id = subj["id"]
                            st.session_state.creating_subject_mode = False
                            st.rerun()
                    with item_r:
                        if st.button("🗑️", key=f"del_subj_btn_{subj['id']}", help="Удалить предмет"):
                            delete_subject(subj["id"])
                            st.rerun()

    with col_add:
        if st.button("+ Добавить предмет", use_container_width=True):
            st.session_state.creating_subject_mode = True
            st.session_state.draft_subject_title = ""
            st.rerun()

    if st.session_state.creating_subject_mode:
        with st.container(border=True):
            st.markdown("#### Введите название предмета")
            entered_title = st.text_input(
                "Название предмета",
                value=st.session_state.draft_subject_title,
                placeholder="Например: История",
                key="create_subj_title_input",
            )
            st.session_state.draft_subject_title = entered_title
            btn_save, btn_cancel = st.columns([2, 1])
            with btn_save:
                if st.button("Создать предмет", type="primary", use_container_width=True):
                    cleaned = entered_title.strip()
                    if not cleaned:
                        st.warning("Введите название предмета.")
                    else:
                        next_id = max([item["id"] for item in st.session_state.subjects], default=0) + 1
                        new_subject = {
                            "id": next_id,
                            "name": cleaned,
                            "topics": [
                                {
                                    "num": 1,
                                    "prio": 2,
                                    "hours": DEFAULT_HOURS_BY_PRIO[2],
                                    "custom": False,
                                    "done": False,
                                }
                            ],
                        }
                        st.session_state.subjects.append(new_subject)
                        st.session_state.active_subj_id = next_id
                        st.session_state.creating_subject_mode = False
                        st.session_state.draft_subject_title = ""
                        st.rerun()
            with btn_cancel:
                if st.button("Отмена", use_container_width=True):
                    st.session_state.creating_subject_mode = False
                    st.session_state.draft_subject_title = ""
                    st.rerun()

    current_subj = get_active_subject()
    if current_subj is not None:
        sid = current_subj["id"]
        with st.container(border=True):
            st.markdown(f"#### Предмет: {current_subj['name']}")
            topic_count = st.number_input(
                "Количество тем",
                min_value=1,
                max_value=50,
                value=int(len(current_subj["topics"])),
                step=1,
                key=f"topics_count_{sid}",
            )
            if int(topic_count) != len(current_subj["topics"]):
                current_subj["topics"] = build_topic_rows(current_subj["topics"], int(topic_count))
                st.rerun()

            for t in current_subj["topics"]:
                t_num = t["num"]
                c_t, c_p, c_h = st.columns([2, 3, 2])
                with c_t:
                    st.write(f"**Тема {t_num}**")
                with c_p:
                    chosen_prio = st.selectbox(
                        "Приоритет",
                        options=[1, 2, 3],
                        format_func=lambda p: PRIO_LABELS[p],
                        index=[1, 2, 3].index(t["prio"]),
                        key=f"prio_{sid}_{t_num}",
                        label_visibility="collapsed",
                    )
                    if chosen_prio != t["prio"]:
                        t["prio"] = chosen_prio
                        if not t["custom"]:
                            t["hours"] = DEFAULT_HOURS_BY_PRIO[chosen_prio]
                        st.rerun()
                with c_h:
                    chosen_hours = st.number_input(
                        "Часы",
                        min_value=0.5,
                        max_value=24.0,
                        value=float(t["hours"]),
                        step=0.5,
                        key=f"hours_{sid}_{t_num}",
                        label_visibility="collapsed",
                    )
                    if float(chosen_hours) != float(t["hours"]):
                        t["hours"] = float(chosen_hours)
                        t["custom"] = True

    st.markdown("---")
    if st.button("Составить план", type="primary", use_container_width=True):
        if not st.session_state.subjects:
            st.warning("Сначала добавьте хотя бы один предмет и задайте темы.")
        else:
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
```[cite: 6]
