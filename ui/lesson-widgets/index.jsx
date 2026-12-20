import React, { useState } from "react";
import { createRoot } from "react-dom/client";
import { JSONUIProvider, Renderer } from "@json-render/react";
import { validateSpec } from "@json-render/core";

function Card({ category, title, children }) {
  return <section className="lesson-aid">
    <div className="lesson-aid-kicker">{category}</div><h3>{title}</h3>
    {children}
  </section>;
}

function Choice({ selected, onClick, children }) {
  return <button type="button" className="aid-choice" aria-pressed={selected} onClick={onClick}>{children}</button>;
}

function Panels({ props, steps }) {
  const [index, setIndex] = useState(0);
  const { title, items } = props;
  return <Card category={steps ? "逐步看" : "切换对照"} title={title}>
    <div className="aid-options" role="group" aria-label={steps ? "选择步骤" : "选择对照"}>
      {items.map((item, i) => <Choice key={i} selected={i === index} onClick={() => setIndex(i)}>
        {steps ? `${i + 1}. ` : ""}{item.title}
      </Choice>)}
    </div>
    <p className="aid-explanation" aria-live="polite">{items[index].body}</p>
  </Card>;
}

const AnswerContext = React.createContext(null);
function Practice({ props, kind }) {
  const bridge = React.useContext(AnswerContext);
  const { title, question, options, correct, explanation } = props;
  const prior = bridge?.previous?.(kind) || [];
  const [choice, setChoice] = useState(prior);
  const locked = React.useRef(Boolean(prior.length));
  const [submitted, setSubmitted] = useState(locked.current);
  const multiple = kind === "multiple", single = kind === "practice";
  const answer = multiple ? (correct || []) : [correct];
  const right = choice.length === answer.length && choice.every(i => answer.includes(i));
  function send(next) {
    if (locked.current || next.length !== (multiple ? 2 : 1)) return;
    locked.current = true;
    if (bridge?.submit?.(kind, props, next) === false) {
      locked.current = false;
      return;
    }
    setSubmitted(true);
  }
  function pick(i) {
    if (locked.current) return;
    const next = !multiple ? [i] : choice.includes(i) ? choice.filter(v => v !== i) : [...choice, i];
    setChoice(next);
    send(next);
  }
  return <Card category="随堂练习 · 不计分" title={title}>
    <p>{question}</p>
    <small>{single ? "单选，选好自动发给导师" : multiple ? "选两项，选满自动发送" : "选一项填空，选好自动发送"}</small>
    <div className="aid-options practice" role="group" aria-label="选择练习答案">
      {options.map((option, i) => <button key={i} type="button" className="aid-choice"
        aria-pressed={choice.includes(i)} disabled={submitted || bridge?.readOnly}
        onClick={() => pick(i)}>{option}</button>)}
    </div>
    {submitted && <p className="aid-explanation" role="status">
      {explanation ? <><strong>{right ? "选对了。" : "这次没选对。"}</strong> {explanation}</>
        : prior.length ? "已发给导师" : "正在请导师反馈…"}
    </p>}
  </Card>;
}

const WEIGHTS = Object.freeze({
  lesson: [3 / 4, 1 / 6, 1 / 12],
  even: [1 / 3, 1 / 3, 1 / 3],
  concentrated: [.90, .05, .05],
});
const PARTICLES = ["A", "B", "C"];

function EssLab({ props }) {
  const [preset, setPreset] = useState("lesson");
  const [weights, setWeights] = useState(WEIGHTS.lesson);
  const [active, setActive] = useState(0);
  const ess = 1 / weights.reduce((sum, w) => sum + w * w, 0);
  function select(key) { setPreset(key); setWeights(WEIGHTS[key]); }
  function change(event) {
    const weight = Number(event.target.value) / 100;
    const [first, second] = [0, 1, 2].filter(i => i !== active);
    const rest = weights[first] + weights[second];
    const split = rest > 1e-9 ? weights[first] / rest : .5;
    const result = [];
    result[active] = weight;
    result[first] = (1 - weight) * split;
    result[second] = (1 - weight) * (1 - split);
    setPreset(null); setWeights(result);
  }
  return <Card category="动手实验 · 3 颗粒子" title={props.title}>
    <p>{props.instruction}</p>
    <div className="aid-options" role="group" aria-label="权重预设">
      {[["lesson", "课里例子"], ["even", "平均分"], ["concentrated", "挤到一颗"]].map(([key, text]) =>
        <Choice key={key} selected={preset === key} onClick={() => select(key)}>{text}</Choice>)}
    </div>
    <div className="aid-ess-grid">
      <div className="aid-weights">
        <div className="aid-options aid-particles" role="group" aria-label="选一颗粒子调权重">
          {PARTICLES.map((p, i) => <Choice key={p} selected={i === active} onClick={() => setActive(i)}>{p}</Choice>)}
        </div>
        <label className="aid-slider">粒子 {PARTICLES[active]} 的权重
          <input type="range" min="0" max="100" step="1" value={Math.round(weights[active] * 100)} onChange={change} />
        </label>
        <div className="aid-bars">
          {weights.map((w, i) => <div className="aid-bar-row" key={i}>
            <span>{PARTICLES[i]}</span><meter min="0" max="1" value={w} aria-label={`粒子 ${PARTICLES[i]} 权重`} /><span>{(w * 100).toFixed(1)}%</span>
          </div>)}
        </div>
      </div>
      <div className={`aid-ess-value ${ess < 1.5 ? "under" : ""}`} aria-live="polite">
        <small>有效样本量 · ESS</small>
        <div><strong data-ess>{ess.toFixed(2)}</strong> <span>/ 3</span></div>
        <p>{ess < 1.5 ? "低于 1.50 · 触发" : "不低于 1.50 · 未触发"}</p>
      </div>
    </div>
    <p className="aid-fineprint">ESS = 1 / Σw²。权重总和为 1；本实验仅在 ESS &lt; N/2 时触发重采样。</p>
  </Card>;
}

const registry = {
  LessonAids: ({ children }) => <div className="lesson-aids" aria-label="互动讲解">{children}</div>,
  LessonSteps: ({ element }) => <Panels steps props={element.props} />,
  LessonCompare: ({ element }) => <Panels props={element.props} />,
  LessonPractice: ({ element }) => <Practice kind="practice" props={element.props} />,
  LessonMultiple: ({ element }) => <Practice kind="multiple" props={element.props} />,
  LessonFill: ({ element }) => <Practice kind="fill" props={element.props} />,
  EssLab: ({ element }) => <EssLab props={element.props} />,
};
const fields = {
  LessonAids: [], LessonSteps: ["title", "items"], LessonCompare: ["title", "items"],
  LessonMultiple: ["title", "question", "options", "correct", "explanation"],
  LessonFill: ["title", "question", "options", "correct", "explanation"],
  LessonPractice: ["title", "question", "options", "correct", "explanation"],
  EssLab: ["title", "instruction"],
};
const validKeys = (value, expected) => value && !Array.isArray(value) && typeof value === "object"
  && Object.keys(value).length === expected.length && expected.every(key => Object.hasOwn(value, key));
const text = (value, limit) => typeof value === "string" && value.trim().length > 0 && value.length <= limit;

function valid(spec) {
  if (!validKeys(spec, ["root", "elements"]) || spec.root !== "lesson") return false;
  const root = spec.elements?.lesson;
  if (!root || root.type !== "LessonAids" || !Array.isArray(root.children) || !root.children.length || root.children.length > 3) return false;
  const expected = ["lesson", ...root.children];
  if (new Set(expected).size !== expected.length || !root.children.every(key => /^aid-[1-3]$/.test(key))
      || !validKeys(spec.elements, expected)) return false;
  if (!validateSpec(spec, {checkOrphans: true}).valid) return false;
  for (const key of expected) {
    const e = spec.elements[key];
    if (!validKeys(e, ["type", "props", "children"]) || !Object.hasOwn(fields, e.type)) return false;
    const hiddenAnswer = ["LessonPractice", "LessonMultiple", "LessonFill"].includes(e.type)
      && validKeys(e.props, ["title", "question", "options"]);
    if (!hiddenAnswer && !validKeys(e.props, fields[e.type])) return false;
    if (key === "lesson") continue;
    if (e.type === "LessonAids" || !Array.isArray(e.children) || e.children.length || !text(e.props.title, 112)) return false;
    if (["LessonSteps", "LessonCompare"].includes(e.type)) {
      if (!Array.isArray(e.props.items) || e.props.items.length < 2
          || e.props.items.length > (e.type === "LessonSteps" ? 4 : 3)
          || !e.props.items.every(item => validKeys(item, ["title", "body"]) && text(item.title, 112) && text(item.body, 520))) return false;
    } else if (["LessonPractice", "LessonMultiple", "LessonFill"].includes(e.type)) {
      if (e.type === "LessonFill" && e.props.question?.split?.("___").length !== 2) return false;
      if (!text(e.props.question, 520) || !Array.isArray(e.props.options)
          || e.props.options.length !== 3 || new Set(e.props.options).size !== 3
          || !e.props.options.every(option => text(option, 192))) return false;
      if (!hiddenAnswer) {
        const indices = e.type === "LessonMultiple" ? e.props.correct : [e.props.correct];
        if (!text(e.props.explanation, 520) || !Array.isArray(indices)
            || indices.length !== (e.type === "LessonMultiple" ? 2 : 1)
            || new Set(indices).size !== indices.length || !indices.every(i => [0, 1, 2].includes(i))) return false;
      }
    } else if (!text(e.props.instruction, 520)) return false;
  }
  return true;
}

class TextFallback extends React.Component {
  state = { broken: false };
  static getDerivedStateFromError() { return { broken: true }; }
  render() { return this.state.broken ? null : this.props.children; }
}

const roots = new Map();
export function mount(host, spec, bridge = null) {
  if (!valid(spec)) return false;
  let root = roots.get(host);
  if (!root) {
    root = createRoot(host);
    roots.set(host, root);
  }
  root.render(<TextFallback><JSONUIProvider registry={registry}>
    <AnswerContext.Provider value={bridge}><Renderer spec={spec} registry={registry} /></AnswerContext.Provider>
  </JSONUIProvider></TextFallback>);
  return true;
}
export function unmount(host) {
  roots.get(host)?.unmount();
  roots.delete(host);
}
export function unmountAll() {
  for (const root of roots.values()) root.unmount();
  roots.clear();
}
