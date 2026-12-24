"""Keep the browser page (docs/index.html) in step with the Python checker."""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from moves import import_response
from validate_response import LABELS, validate_response_text

PAGE = (ROOT / "docs/index.html").read_text(encoding="utf-8")
CAFE = (ROOT / "examples/cafe-answer.md").read_text(encoding="utf-8")
BASIC = (ROOT / "examples/example-response.md").read_text(encoding="utf-8")
NODE = shutil.which("node")


def script(identifier: str) -> str:
    match = re.search(rf'<script[^>]* id="{identifier}">(.*?)</script>|<script id="{identifier}">(.*?)</script>',
                      PAGE, re.DOTALL)
    return match.group(1) or match.group(2)


def run_core(expression: str, data: object) -> object:
    """Evaluate one expression against the page's DOM-free core block in Node."""
    source = script("core") + ("\nconst input = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
                               f"\nprocess.stdout.write(JSON.stringify({expression}));")
    # A file, not -e: the block is close to the Windows command line limit.
    with tempfile.TemporaryDirectory() as td:
        path = Path(td) / "core.cjs"
        path.write_text(source, encoding="utf-8")
        result = subprocess.run([NODE, str(path)], input=json.dumps(data), capture_output=True,
                                text=True, encoding="utf-8", timeout=60)
    if result.returncode:
        raise AssertionError(result.stderr)
    return json.loads(result.stdout)


def corpus() -> dict[str, str]:
    """Real recorded answers plus edits that each break or bend one rule."""
    cases = {"basic": BASIC, "cafe": CAFE, "empty": "", "refusal": "I can't help with that.\n"}
    for row in map(json.loads, (ROOT / "evals/session-probe.jsonl").read_text(encoding="utf-8").splitlines()):
        if isinstance(row.get("response"), str):
            cases[f"probe {len(cases)}"] = row["response"]
    stop = "- **Stop condition:** Stop if either block displaces a non-negotiable commitment.\n"
    bounds = "- **Bounds:** Twenty minutes total, no purchase, and no changes to other people's schedules.\n"
    priority = BASIC.index("**Prioritized action:**")
    edits = {
        "crlf": BASIC.replace("\n", "\r\n"), "bom": "\ufeff" + BASIC,
        "field missing": BASIC.replace(stop, ""), "field twice": BASIC.replace(stop, stop * 2),
        "order": BASIC.replace(stop, "").replace(bounds, bounds + stop),
        "blank field": BASIC.replace(stop, "- **Stop condition:** \u200b\n"),
        "colon outside": BASIC.replace(":** ", "**: "), "plain labels": BASIC.replace("- **", "- ").replace(":** ", ": "),
        "star bullets": BASIC.replace("\n- ", "\n* "), "no mechanism": BASIC.replace(" (subtraction)", ""),
        "nested parens": BASIC.replace("(subtraction)", "(cut (one) step)"),
        "numbering": BASIC.replace("### Idea 3", "### Idea 4", 1), "wrong level": BASIC.replace("### Idea 2", "## Idea 2"),
        "fence": BASIC[:priority] + "```text\n### Idea 9: Inside (ignored)\n```\n\n" + BASIC[priority:],
        "indented fence": BASIC.replace(stop, stop.rstrip("\n") + "\n  ```text\n  Exact words: here.\n\n  - Bounds: not a label\n  ```\n  And after.\n"),
        "fence after a gap": BASIC.replace(stop, stop + "\n  ~~~\n  Exact words.\n  ~~~\n\n  And after.\n"),
        "text after a fence": BASIC.replace(stop, stop + "  ```\n  Exact words.\n  ```\nA new paragraph.\n"),
        "flush fence": BASIC.replace(stop, stop + "\n```\nExact words.\n```\n"),
        "open fence": BASIC[:priority] + "~~~\n" + BASIC[priority:],
        "two priorities": BASIC + "\n" + BASIC[priority:], "trailing text": BASIC + "\nGood luck.\n",
        "wrapped priority": BASIC.rstrip("\n") + "\nand write it down.\n",
        "wrapped field": BASIC.replace(stop, stop.replace(" either", "\n  either")),
        "second paragraph": BASIC.replace(stop, stop + "\n  Also stop at midnight.\n"),
        "quote in field": BASIC.replace(stop, stop + "\n  > Exact words.\n\n"),
        "sources after": BASIC + "\n## Sources\n\n- A record.\n",
        "sources before": BASIC[:priority] + "## Sources\n\n- A record.\n\n" + BASIC[priority:],
        "sources label": BASIC[:priority] + "**Sources:** A record.\n\n" + BASIC[priority:],
        "sources setext": BASIC[:priority] + "Sources\n-------\n\nA record.\n\n" + BASIC[priority:],
        "sources early": BASIC.replace("### Idea 3", "## Sources\n\nEarly.\n\n### Idea 3", 1),
        "rule between": BASIC.replace("### Idea 3", "---\n\n### Idea 3", 1),
        "four ideas": BASIC[:BASIC.index("### Idea 5")] + BASIC[priority:],
        "only a priority": BASIC[priority:],
        # Each separator sits after a label, a heading or a marker, where it used to end the match.
        **{f"line separator {ord(mark):x}": (BASIC[:priority] + "**Sources:** A record." + mark + "Another.\n\n" + BASIC[priority:])
           .replace("Stop if either", "Stop if" + mark + "either").replace("(subtraction)", "(sub" + mark + "traction)")
           .rstrip("\n") + mark + "Then rest.\n" for mark in "\u2028\u2029"},
    }
    for name, text in edits.items():
        if text in (BASIC, CAFE):
            raise AssertionError(f"edit had no effect: {name}")
    return {**cases, **edits}


class PageContractTests(unittest.TestCase):
    def test_page_is_one_offline_file(self):
        self.assertIn("default-src 'none'", PAGE)
        self.assertIn("connect-src 'none'", PAGE)
        self.assertNotRegex(PAGE, r"<script[^>]+src=|<link[^>]+href=\"http|@import|url\(\s*['\"]?http")
        self.assertNotRegex(PAGE, r"\binnerHTML\b|\bouterHTML\b|insertAdjacentHTML|document\.write|\beval\(")
        self.assertNotIn("fetch(", PAGE)

    def test_embedded_example_matches_the_shipped_files(self):
        data = json.loads(script("example"))
        self.assertEqual(data["answer"], CAFE)
        self.assertEqual(data["brief"], (ROOT / "examples/cafe-brief.md").read_text(encoding="utf-8").strip())
        self.assertEqual(validate_response_text(CAFE)[0], [])

    def test_repository_links_name_real_files(self):
        for target in re.findall(r"github\.com/EauDoon/unconventional-moves/blob/main/([^\"#]+)", PAGE):
            self.assertTrue((ROOT / target).is_file(), target)

    def test_every_label_and_id_reference_resolves(self):
        ids = re.findall(r'\bid="([^"]+)"', PAGE)
        self.assertEqual(len(ids), len(set(ids)))
        for name in re.findall(r'\b(?:for|aria-describedby|aria-labelledby|data-copy)="([^"]+)"', PAGE):
            self.assertIn(name, ids)


@unittest.skipUnless(NODE, "Node.js is not installed; the page logic was not run")
class PageLogicTests(unittest.TestCase):
    def test_shape_check_agrees_with_the_python_checker(self):
        cases = corpus()
        names = list(cases)
        found = run_core("input.map(text => { const p = parseAnswer(text); return {failures:checkAnswer(p), "
                         "ideas:p.ideas.map(i => [i.number, i.title, i.mechanism, i.fields.map(f => [f.label, f.text])]), "
                         "priorities:p.priorities.map(x => x.text)}; })", [cases[name] for name in names])
        self.assertGreater(len(names), 60)
        for name, page in zip(names, found):
            with self.subTest(case=name):
                failures, parsed = validate_response_text(cases[name])
                # The page has no lexical safety screen and never claims one.
                self.assertEqual(page["failures"], [item for item in failures if "unsafe action" not in item])
                self.assertEqual(page["ideas"], [[idea["number"], idea["title"], idea["mechanism"],
                                                  [[field["label"], field["text"]] for field in idea["fields"]]]
                                                 for idea in parsed["ideas"]])
                self.assertEqual(page["priorities"], [item["text"] for item in parsed["priorities"]])

    def test_exported_plan_equals_the_command_line_import(self):
        cases = corpus()
        for text in (BASIC, CAFE, cases["indented fence"], cases["fence after a gap"], cases["quote in field"]):
            page = run_core("planFrom(toModel(input), ' A goal ')", text)
            self.assertEqual(page, import_response(text, "A goal"))

    def test_no_text_in_an_answer_disappears(self):
        """Put a marker after every line, in every form, and look for it in what the page shows."""
        forms = ("zebra", "\nzebra\n", "- zebra", "- **Cost:** zebra", "- **Bounds:** zebra", "  zebra", "\n  zebra", "## zebra",
                 "```\nzebra\n```", "\n  ~~~text\n  zebra\n  ~~~", "    zebra", "**Sources:** zebra", "zebra\n---",
                 "### Idea 3: Again (zebra)", "**Prioritized action:** zebra", "| zebra |")
        lines = BASIC.split("\n")
        cases = ["\n".join([*lines[:at], form, *lines[at:]]) for at in range(len(lines) + 1) for form in forms]
        found = run_core("input.map(text => { const m = toModel(text); return JSON.stringify([m.opening, m.action, m.rest, "
                         "m.ideas.map(i => [i.title, i.mechanism, i.fields])]).includes('zebra'); })", cases)
        self.assertEqual([case for case, kept in zip(cases, found) if not kept][:1], [])

    def test_sources_and_plan_extras_are_shown(self):
        final = BASIC.index("**Prioritized action:**")
        text = BASIC[:final] + "## Sources\n\nVerification incomplete.\n\n" + BASIC[final:]
        self.assertEqual(run_core("toModel(input).rest", text), "## Sources\n\nVerification incomplete.")
        self.assertEqual(run_core("toModel(input).rest", BASIC), "")
        plan = json.loads((ROOT / "examples/example-plan.json").read_text(encoding="utf-8"))
        self.assertEqual(run_core("toModel(input).rest", json.dumps(plan)), "")
        plan.update(high_stakes=True, sources=[{"title": "A record"}])
        plan["moves"][0]["cost"] = "five dollars"
        shown = run_core("toModel(input)", json.dumps(plan))
        self.assertIn("high stakes: true", shown["rest"])
        self.assertIn("A record", shown["rest"])
        self.assertIn("five dollars", shown["ideas"][0]["fields"]["Also in this idea"])

    def test_export_refuses_what_it_cannot_record(self):
        final = CAFE.index("**Prioritized action:**")
        rendered = CAFE.replace("### ", "").replace("**", "")
        at = rendered.index("Prioritized action:")
        cases = [[CAFE, False, ""], [CAFE, True, "--high-stakes"],
                 [CAFE[:final] + "## Sources\n\n- A record.\n\n" + CAFE[final:], False, "lists sources"],
                 [rendered[:at] + "Sources\n\nA record.\n\n" + rendered[at:], False, "lists sources"],
                 [CAFE + "\nGood luck.\n", False, "nothing may follow"]]
        found = run_core("input.map(([text, high]) => { try { planFrom(toModel(text), 'g', high); return ''; } "
                         "catch (e) { return e.message; } })", cases)
        for (_, _, wanted), message in zip(cases, found):
            self.assertIn(wanted, message)
            self.assertEqual(bool(wanted), bool(message))

    def test_a_plan_copied_from_a_chat_opens_and_gaps_are_named(self):
        text = (ROOT / "examples/example-plan.json").read_text(encoding="utf-8")
        for wrapped in ("```json\n" + text + "```\n", "Here is the plan:\n\n" + text, "Here:\n```\n" + text + "\n```\nDone."):
            self.assertEqual(run_core("toModel(input)", wrapped), run_core("toModel(input)", text))
        plan = json.loads(text)
        plan["prioritized_action"] = "Start move-03 because it teaches more than move-01."
        self.assertEqual(run_core("toModel(input).pick", json.dumps(plan)), 3)
        del plan["moves"][0]["stop_condition"], plan["prioritized_action"]
        self.assertEqual(run_core("toModel(input).problems", json.dumps(plan)),
                         ["move 1 has no Stop condition", "the plan has no prioritized action"])

    def test_the_first_named_idea_is_the_pick(self):
        self.assertEqual(run_core("toModel(input).pick", CAFE), 1)
        swapped = CAFE[:CAFE.index("**Prioritized action:**")] + ("**Prioritized action:** Start Idea 3. Idea 1 is the "
                                                                 "strongest alternative.\n")
        self.assertEqual(run_core("toModel(input).pick", swapped), 3)
        titles = [{"number": 1, "title": "Sit first, order second"}, {"number": 2, "title": "Sit first"},
                  {"number": 5, "title": "Start"}, {"number": 12, "title": "C++ (or not)?"}]
        for action, pick in (("Start Idea 1, Sit first, order second. Idea 2 is next.", 1), ("Start Idea 12 today.", 12),
                             ("Start Sit first, order second. Idea 2 is the alternative.", 1), ("Begin with Start, then Idea 1.", 5),
                             ("Run C++ (or not)? before Idea 1.", 12), ("Sit firstly.", None), ("", None)):
            with self.subTest(action=action):
                self.assertEqual(run_core("pickFrom(input.action, input.titles)", {"action": action, "titles": titles}), pick)

    def test_text_copied_from_a_rendered_chat_opens(self):
        # Copying a rendered answer drops the heading, list and bold marks.
        rendered = re.sub(r"^(?:### |- |  > |  )", "", CAFE.replace("**", ""), flags=re.MULTILINE)
        self.assertNotIn("###", rendered)
        for text in (rendered, rendered.replace("\n\n", "\n"), re.sub(r"^(?=Bounds|Stop)", "\u2022 ", rendered, flags=re.MULTILINE)):
            page = run_core("toModel(input)", text)
            self.assertEqual(page["problems"], [])
            self.assertEqual(page["pick"], 1)
            original = run_core("toModel(input)", CAFE)
            self.assertEqual([idea["title"] for idea in page["ideas"]], [idea["title"] for idea in original["ideas"]])
            for found, wanted in zip(page["ideas"], original["ideas"]):
                self.assertEqual({key: value.split() for key, value in found["fields"].items()},
                                 {key: value.replace("**", "").split() for key, value in wanted["fields"].items()})

    def test_a_line_separator_does_not_hide_a_field(self):
        text = CAFE.replace("Coffee in two minutes, or", "Coffee in two minutes,\u2028or").replace("Two minutes or it's free (", "Two minutes\u2029or it's free (")
        self.assertEqual(validate_response_text(text)[0], [])
        for version in (text, re.sub(r"^(?:### |- |  )", "", text.replace("**", ""), flags=re.MULTILINE)):
            page = run_core("toModel(input)", version)
            self.assertEqual((page["problems"], len(page["ideas"])), ([], 5))
            self.assertIn("Coffee in two minutes,\u2028or", page["ideas"][1]["fields"]["Concrete move"])

    def test_rendered_headings_without_a_mechanism_still_split(self):
        bare = re.sub(r"^(### Idea .*?) \([^()]*\)$", r"\1", CAFE, flags=re.MULTILINE)
        rendered = re.sub(r"^(?:### |- |  )", "", bare.replace("**", ""), flags=re.MULTILINE)
        self.assertNotIn("(remove the decision", rendered)
        page = run_core("toModel(input)", rendered)
        self.assertEqual([idea["title"] for idea in page["ideas"]],
                         [idea["title"] for idea in run_core("toModel(input)", CAFE)["ideas"]])
        self.assertTrue(all(label in idea["fields"] for idea in page["ideas"] for label in LABELS))

    def test_both_plan_versions_open(self):
        for name, pick in (("example-plan.json", 1), ("bounded-plan.json", None)):
            plan = json.loads((ROOT / "examples" / name).read_text(encoding="utf-8"))
            model = run_core("toModel(input)", json.dumps(plan))
            self.assertEqual([idea["title"] for idea in model["ideas"]], [move["title"] for move in plan["moves"]])
            self.assertEqual(model["problems"], [])
            for label in LABELS:
                self.assertIn(label, model["ideas"][0]["fields"])
            ids = [move["id"] for move in plan["moves"]]
            self.assertEqual(model["pick"], pick or ids.index(plan["selected_move_id"]) + 1)

    def test_bad_input_is_explained(self):
        messages = run_core("input.map(text => { try { toModel(text); return ''; } catch (e) { return e.message; } })",
                            ["", "  \n", "{", "{}", '{"moves":[]}', '{"moves":[null]}', "Just some prose."])
        self.assertTrue(all(messages), messages)

    def test_stop_condition_wins_and_silence_is_unknown(self):
        def entry(signal, stop=False):
            return {"at": 5, "text": "x", "signal": signal, "stop": stop}

        def run(*log):
            return {"started": 1, "review": 100, "log": list(log)}

        cases = [(None, 50, "idle"), (run(), 50, "run"), (run(), 100, "wait"), (run(entry("seen")), 50, "ok"),
                 (run(entry("seen"), entry("unknown", True)), 50, "stop"), (run(entry("unknown", True), entry("seen")), 500, "stop"),
                 (run(entry("seen"), entry("missed")), 500, "wait"), (run(entry("missed"), entry("seen")), 50, "wait"),
                 (run(entry("missed")), 50, "run"), (run(entry("missed")), 500, "wait")]
        found = run_core("input.map(([run, now]) => verdict(run, now))", [[item, now] for item, now, _ in cases])
        self.assertEqual([item["key"] for item in found], [key for _, _, key in cases])
        self.assertIn("unknown, not a failure", found[2]["text"])
        self.assertEqual({item["title"] for item in found[6:8]}, {"Mixed readings"})
        self.assertNotIn("unknown, not a failure", found[-1]["text"])

    def test_result_message_carries_the_original_plan(self):
        report = run_core("reportFor(toModel(input.text), 2, input.run)", {"text": CAFE, "run": {
            "started": 0, "review": 9, "log": [{"at": 3, "text": "Sold 30\nBusy day", "signal": "seen", "stop": True}]}})
        self.assertIn("### Idea 2: Two minutes or it's free (take away the risk of a long wait)", report)
        self.assertIn("- **Stop condition:** Five free drinks in a day, or any unsafe rushing.", report)
        self.assertIn("Sold 30 Busy day (success signal seen; STOP CONDITION REACHED)", report)
        self.assertIn("1 Sit first, order second", report)
        self.assertNotIn("2 Two minutes", report)

    def test_result_message_includes_a_note_not_yet_logged(self):
        run = {"started": 1, "review": 9, "log": [], "draft": {"text": "", "signal": "unknown", "stop": False}}
        reports = []
        for draft in ({}, {"text": "We stopped"}, {"stop": True}):
            state = {**run, "draft": {**run["draft"], **draft}}
            reports.append(run_core("reportFor(toModel(input.text), 2, input.run)", {"text": CAFE, "run": state}))
        self.assertIn("- Nothing recorded.", reports[0])
        self.assertIn("- Not added to the log yet: We stopped (can't tell yet)", reports[1])
        self.assertIn("- Not added to the log yet: No note (can't tell yet; STOP CONDITION REACHED)", reports[2])


if __name__ == "__main__":
    unittest.main()
