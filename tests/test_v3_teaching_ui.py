"""The optional renderer has no authority over formal learning state."""
from copy import deepcopy
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest

from app.services.llm import ModelCallBudget
from app.v3.learning_api import create_learning_app
from app.v3.model_content import ContentModel
from app.v3.teaching_ui import compile_teaching_ui
from tests.day11_support import FakeLearningModel, build_frozen_project, learning_event
from tests import test_v3_tutor as tutor
from tests.test_v3_model_content import Wire


STEPS = {"kind": "steps", "title": "变量怎么改变", "items": [
    {"title": "先赋值", "body": "把值存入变量。"},
    {"title": "再读取", "body": "读取的是更新后的值。"},
]}
ESS = {"kind": "ess", "title": "看看 ESS", "instruction": "拖动颗粒的权重看变化。"}
PRACTICE = {"kind": "practice", "title": "做一题", "question": "哪个有三个字？",
            "options": ["一", "两个", "三个字"], "correct": 2, "explanation": "数一数每个选项。"}
TEXT = "赋值会更新变量，之后读取的是新值。"


@pytest.mark.parametrize("wrong", [None, [], "", {"kind": "steps"}, [dict(STEPS, type="iframe")],
    [dict(STEPS, action="start_quiz")], [dict(PRACTICE, correct=True)], [dict(PRACTICE, correct=3)],
    [dict(PRACTICE, options=["重复", "重复", "重复"])], [STEPS] * 4, [ESS]])
def test_only_authorized_read_only_aids_become_specs(wrong):
    assert compile_teaching_ui(wrong) is None


def test_compile_only_known_types_and_omits_invalid_or_duplicate_entries():
    result = compile_teaching_ui([STEPS, STEPS, ESS], allow_ess=True)
    assert result["version"] == "lesson-ui-1"
    assert [result["spec"]["elements"][k]["type"] for k in ("aid-1", "aid-2")] == ["LessonSteps", "EssLab"]
    assert not compile_teaching_ui([STEPS], text_allowed=lambda text: "更新" not in text)


@pytest.mark.parametrize("suggestion, has_ui", [([STEPS], True), ([{"kind":"iframe"}], False), ("非数组", False),
    ([dict(STEPS, title="你已经通过本课程")], False), ([ESS], False), (None, False)])
def test_real_wire_shape_keeps_text_citations_and_same_budget(suggestion, has_ui):
    model = Wire({"text": TEXT, "citation_refs": ["b1"], "teaching_aids": suggestion})
    budget = ModelCallBudget()
    result = tutor.generate(ContentModel(model), interactive=True, budget=budget)
    assert result.text == TEXT and result.citations[0].chunk_id == "chunk-1"
    assert ("teaching_ui" in result.model_dump()) is has_ui
    assert "teaching_aids" not in result.model_dump()
    assert budget.request_count == 1 and budget.output_repair_count == 0


def test_does_not_generate_for_remediation_or_allow_model_to_supply_raw_spec():
    result = tutor.generate(tutor.FakeModel(tutor.reply(teaching_ui={"unexpected":"untrusted"}, teaching_aids=[STEPS])),
        interactive=True, mode="remediate")
    assert result.teaching_ui is None


class LessonModel(FakeLearningModel):
    def _invoke(self, schema, messages):
        out = super()._invoke(schema, messages)
        if schema == "TutorReply":
            out["teaching_aids"] = [deepcopy(STEPS)]
        return out


def test_public_api_reload_and_off_switch_keep_text_and_do_not_advance(tmp_path, monkeypatch):
    monkeypatch.delenv("SKILLTREE_INTERACTIVE_TUTOR", raising=False)
    model=LessonModel()
    frozen=build_frozen_project(tmp_path/"session", node_count=1, model=model)
    app=create_learning_app(frozen["paths"], llm=model)
    with TestClient(app) as client:
        path="/projects/"+frozen["project_id"]
        response=client.post(path+"/begin",json={"request_id":str(uuid4())})
        assert response.status_code==200
        first=response.json()
        assert first["page_state"]=="learning"
        assert first["completed_node_ids"]==[] and first["rounds"]["effective_rounds"]==0
        public=first["conversation"][-1]
        assert public["teaching_ui"]==first["tutor"]["teaching_ui"]
        assert public["citations"] and "teaching_aids" not in str(first)
        assert client.get(path).json()["conversation"][-1]==public
        assert model.call_counts["TutorReply"]==1
        monkeypatch.setenv("SKILLTREE_INTERACTIVE_TUTOR","0")
        plain=client.get(path).json()
        assert "teaching_ui" not in plain["conversation"][-1]
        assert plain["tutor"]["text"]==first["tutor"]["text"]
        assert model.call_counts["TutorReply"]==1


@pytest.mark.parametrize("mode, cue", [
    ("normal", "当前节点的首次讲解"),
    ("qa", "一句话能讲清的追问，返回[]"),
    ("remediate", None),
    ("review", None),
])
def test_opening_prefers_grounded_card_without_forcing_cards_in_other_modes(mode, cue):
    answer = tutor.FakeModel(tutor.reply(text=TEXT))
    budget = ModelCallBudget()
    result = tutor.generate(answer, mode=mode, question="什么是赋值？" if mode == "qa" else None,
                            interactive=True, budget=budget)
    rules = tutor.input_data(answer).get("teaching_ui_rules")
    if cue:
        assert cue in rules
        assert "只依据本轮教学材料" in rules
        assert ("先输出完整的 text" in rules) is (mode == "normal")
        assert ("不需要等学员追问" in rules) is (mode == "normal")
    else:
        assert rules is None
    # Unsupported/omitted UI never delays or invalidates a good text response.
    assert result.text == TEXT and result.citations and result.teaching_ui is None
    assert budget.request_count == 1
