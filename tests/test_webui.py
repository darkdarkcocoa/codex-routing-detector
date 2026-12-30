"""Web UI logic tests: drive WebApp without a window (window=None) and read the view model the
page would render. No codex process is launched: run_capture() is replaced by the fixture runs."""
import base64
import importlib.util
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import codex_routing_assets as assets  # noqa: E402
import codex_routing_detector as cmc  # noqa: E402
import codex_routing_detector_gui as gui  # noqa: E402
import codex_routing_live as live  # noqa: E402
import codex_routing_proxy as crp  # noqa: E402
import codex_routing_webui as webui  # noqa: E402


def plain(text: str) -> str:
    """The verdict paragraph marks model names **bold** for the page; compare the words."""
    return text.replace("**", "")


def msg(direction: str, obj: dict, conn: int = 1) -> crp.WsMessage:
    return crp.WsMessage(direction, json.dumps(obj), time.time(), conn)


def flat(nodes):
    """Every agent on the map, parents before their children."""
    return [x for n in nodes for x in [n] + flat(n["kids"])]


class WebUiBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.orig_capture, cls.orig_find = cmc.run_capture, cmc.find_codex
        assert gui.install_fake_runner(), "fixtures missing"

    @classmethod
    def tearDownClass(cls):
        cmc.run_capture, cmc.find_codex = cls.orig_capture, cls.orig_find

    def setUp(self):
        os.environ[gui.SETTINGS_ENV] = str(pathlib.Path(tempfile.mkdtemp()) / "settings.json")
        self.app = webui.WebApp(lang="en", fake=True, update_check=False, confirm=False)

    def tearDown(self):
        self.app.shutdown()

    def wait_done(self, seconds: float = 20.0):
        end = time.time() + seconds
        while time.time() < end:
            if self.app.worker is None and self.app.result is not None:
                return
            time.sleep(0.05)
        self.fail("check did not finish in time")

    def wait_vm(self, pred, seconds: float = 5.0):
        end = time.time() + seconds
        while time.time() < end:
            vm = self.app.build_vm()
            if pred(vm):
                return vm
            time.sleep(0.05)
        self.fail("view model never satisfied the condition")


class CheckFlow(WebUiBase):
    def test_check_fills_rows_and_verdict(self):
        self.app.set_option("model", "gpt-6-astra")
        self.app.start_check(confirm=False)
        self.assertEqual(self.app.build_vm()["check"]["phase"], "running")
        self.assertFalse(self.app.build_vm()["check"]["canCheck"])
        self.wait_done()
        vm = self.app.build_vm()
        c = vm["check"]
        self.assertEqual(self.app.result.overall, "REROUTED")
        self.assertEqual(c["tone"], "bad")
        self.assertEqual(c["chip"], webui.UI["en"]["chipBad"])
        self.assertEqual(len(c["rows"]), 2)  # warm-up + turn, no control probe
        self.assertEqual(c["rows"][0]["requested"], "gpt-6-astra")
        self.assertEqual(c["rows"][0]["served"], "gpt-5.6-luna")
        self.assertEqual(c["rows"][0]["tone"], "bad")
        self.assertIn("plan=pro", c["details"])
        self.assertIn("logs:", c["details"])
        self.assertTrue(c["canCopy"] and c["canJson"] and c["canLogs"])
        self.assertTrue(c["canCheck"])
        report = self.app.copy_report()
        self.assertIn("resp_", report["text"])

    def test_window_runs_no_control_probe(self):
        self.assertIsNone(self.app.options().control)

    def test_language_toggle_keeps_the_result(self):
        self.app.set_option("model", "gpt-6-astra")  # not this machine's config.toml default
        self.app.start_check(confirm=False)
        self.wait_done()
        self.app.set_lang("ko")
        vm = self.app.build_vm()
        self.assertEqual(vm["lang"], "ko")
        self.assertEqual(vm["check"]["head"], webui.UI["ko"]["badHead"])
        self.assertEqual(len(vm["check"]["rows"]), 2)
        self.assertIn("gpt-6-astra 모델을 불렀는데", plain(vm["check"]["brief"]))
        self.assertIn("gpt-5.6-luna 모델이 대답했어요", plain(vm["check"]["brief"]))

    def test_unsupported_maps_to_warn_tone(self):
        self.app.set_option("model", "gpt-5.6-sol")  # the sol fixture is a capacity error
        self.app.start_check(confirm=False)
        self.wait_done()
        c = self.app.build_vm()["check"]
        self.assertEqual(c["tone"], "warn")
        self.assertEqual(c["chip"], webui.UI["en"]["chipWarn"])

    def test_repeat_is_clamped(self):
        self.app.set_option("repeat", "99")
        self.assertEqual(self.app.opt["repeat"], webui.MAX_REPEAT)
        self.app.set_option("repeat", "0")
        self.assertEqual(self.app.opt["repeat"], 1)
        self.app.set_option("repeat", "junk")
        self.assertEqual(self.app.opt["repeat"], 1)

    def test_confirm_dialog_flow_and_skip_is_remembered(self):
        app = webui.WebApp(lang="en", fake=True, update_check=False, confirm=True)
        try:
            ask = app.request_check()
            self.assertIsNotNone(ask)
            self.assertIn("gpt-", ask["body"])
            self.assertIsNone(app.worker)  # not started yet
            app.run_check_confirmed(skip=True)
            self.assertIsNotNone(app.worker)
            self.assertTrue(gui.load_settings().get("skip_confirm"))
            end = time.time() + 20
            while app.worker is not None and time.time() < end:
                time.sleep(0.05)
            self.assertIsNone(app.request_check())  # second run starts without a dialog
            end = time.time() + 20
            while app.worker is not None and time.time() < end:
                time.sleep(0.05)
        finally:
            app.shutdown()

    def test_fatal_error_keeps_ui_usable(self):
        self.app.result = cmc.CheckResult(error="boom", error_kind="codex_missing")
        self.app.phase = "done"
        c = self.app.build_vm()["check"]
        self.assertEqual(c["tone"], "warn")
        self.assertIn("boom", c["details"])
        self.assertIn(self.app.s("codex_hint"), c["details"])
        self.assertIn("codex · auto-detect", c["details"])  # the old hint named a "Codex..." button
        self.assertTrue(c["canCopy"])
        self.assertFalse(c["canJson"] or c["canLogs"])

    def test_page_builds_with_embedded_assets(self):
        page = webui.build_page()
        self.assertIn("data:image/png;base64,", page)
        self.assertNotIn("__MASCOT__", page)
        # regression: asset-token replacement must never rewrite the page's own script
        # (a JS global named like a token once became "window.data:image/png..." — a syntax error)
        self.assertIn("window.MOOD_IDLE_SRC", page)
        self.assertNotIn("window.data:", page)
        for anchor in ("c-hero", "l-hero", "sel-model", "btn-livecopy", "c-details"):
            self.assertIn(anchor, page)

    def test_js_api_facade_exposes_only_methods(self):
        # regression: handing WebApp itself to pywebview made it crawl the window/threads
        # (public attributes are walked recursively to build the JS bridge)
        api = webui.JsApi(self.app)
        public = [n for n in dir(api) if not n.startswith("_")]
        self.assertEqual(sorted(public), sorted(webui.JsApi._METHODS))
        for n in public:
            self.assertTrue(callable(getattr(api, n)), n)
        self.assertIsNone(api.request_check())  # delegation reaches the app (confirm off -> starts)
        self.wait_done()

    def test_vm_is_json_serializable(self):
        self.app.start_check(confirm=False)
        self.wait_done()
        json.dumps(self.app.build_vm())


@unittest.skipUnless(crp.have_crypto(), "cryptography not installed")
class LiveFlow(WebUiBase):
    def start(self):
        self.app.start_live(confirm=False)
        self.assertIsNotNone(self.app.monitor)

    def feed(self, *messages):
        for m in messages:
            self.app.monitor.events.put(("message", m))

    def test_map_puts_nested_agents_under_their_parent(self):
        self.start()
        for conn, agent in enumerate(("/root", "/root/a", "/root/a/b", "/root/x/y"), 1):
            self.feed(msg("c2s", {"type": "response.create", "model": "gpt-6.3-astra", "client_metadata": {
                "x-codex-turn-metadata": json.dumps({"agent_name": agent})}}, conn))
        vm = self.wait_vm(lambda v: len(flat(v["live"]["map"])) == 4)
        root = vm["live"]["map"][0]
        self.assertEqual([k["name"] for k in root["kids"]], ["Sub 1 · a", "Sub 3 · x/y"])
        self.assertEqual([k["name"] for k in root["kids"][0]["kids"]], ["Sub 2 · b"])
        self.assertEqual({n["tone"] for n in flat(vm["live"]["map"])}, {"wait"})
        self.app.stop_live()  # nobody waits for an answer any more
        self.assertEqual({n["tone"] for n in flat(self.app.build_vm()["live"]["map"])}, {"warn"})

    def test_sub_agents_have_a_name_and_a_summary(self):
        def ask(agent, model, conn):
            return msg("c2s", {"type": "response.create", "model": model, "input": [{"role": "user"}],
                               "client_metadata": {"x-codex-turn-metadata": json.dumps({"agent_name": agent})}}, conn)

        def done(rid, model, conn):
            return msg("s2c", {"type": "response.completed", "response": {"id": rid, "model": model,
                                                                          "status": "completed"}}, conn)
        self.start()
        self.feed(ask("/root", "gpt-6.3-astra", 1), done("a", "gpt-6.3-astra", 1))
        vm = self.wait_vm(lambda v: len(v["live"]["rows"]) == 1)
        self.assertEqual((vm["live"]["rows"][0]["agent"], vm["live"]["map"]), ("main", []))
        self.feed(ask("/root/tests", "gpt-6-luna", 2), done("b", "gpt-6-luna", 2),
                  ask("/root/docs", "gpt-6.3-astra", 3), done("c", "gpt-5.6-luna", 3))
        vm = self.wait_vm(lambda v: len(v["live"]["rows"]) == 3)
        self.assertEqual([(r["agent"], r["sub"]) for r in vm["live"]["rows"]],
                         [("main", False), ("Sub 1 · tests", True), ("Sub 2 · docs", True)])
        self.assertEqual([(a["name"], a["requested"], [(m["model"], m["other"]) for m in a["served"]], a["count"], a["bad"], a["tone"])
                          for a in flat(vm["live"]["map"])], [
            ("main", "gpt-6.3-astra", [("gpt-6.3-astra", False)], "1 response", "", "ok"),
            ("Sub 1 · tests", "gpt-6-luna", [("gpt-6-luna", False)], "1 response", "", "ok"),
            ("Sub 2 · docs", "gpt-6.3-astra", [("gpt-5.6-luna", True)], "1 response", "1 rerouted", "bad")])
        # the card names the model that was swapped, not the one the other sub-agent asked for and got
        self.assertIn("Codex called gpt-6.3-astra, but 1 of 3 responses came from gpt-5.6-luna", plain(vm["live"]["brief"]))
        self.app.set_lang("ko")
        live_vm = self.app.build_vm()["live"]
        self.assertEqual((live_vm["rows"][0]["agent"], flat(live_vm["map"])[2]["bad"]), ("메인", "바꿔치기 1번"))
        self.app.stop_live()
        self.app.clear_live()
        self.assertEqual(self.app.build_vm()["live"]["map"], [])

    def test_lookout_follows_the_session(self):
        def mood():
            return self.app.build_vm()["live"]["buddy"]

        def answer(rid, model, status="completed"):
            return msg("s2c", {"type": "response." + status, "response": {"id": rid, "model": model, "status": status}})
        self.assertEqual(mood(), "idle")
        self.start()
        self.assertEqual(mood(), "run")
        self.feed(msg("c2s", {"type": "response.create", "model": "gpt-6-astra", "input": [{"role": "user"}]}),
                  answer("a", "gpt-6-astra"))
        self.wait_vm(lambda v: len(v["live"]["rows"]) == 1 and v["live"]["buddy"] == "ok")
        self.feed(answer("b", "gpt-5.6-luna"))
        self.wait_vm(lambda v: v["live"]["buddy"] == "bad")
        self.app.stop_live()
        self.assertEqual(mood(), "idle")
        self.start()
        self.app.clear_live()
        self.feed(msg("c2s", {"type": "response.create", "model": "gpt-6-astra", "input": [{"role": "user"}]}),
                  answer("c", "gpt-6-astra", "failed"))
        self.wait_vm(lambda v: v["live"]["buddy"] == "warn")

    def test_live_rows_summary_stop_and_clear(self):
        self.start()
        vm = self.wait_vm(lambda v: "proxy listening" in v["live"]["notes"])
        self.assertTrue(vm["live"]["on"])
        self.assertEqual(vm["live"]["tone"], "running")
        self.assertIn("127.0.0.1:", vm["live"]["status"])
        self.app.monitor.events.put(("ws_open", {"conn": 1, "routing_hint": "model=gpt-6-astra;tier=priority",
                                                 "watched": True, "deflate": True}))
        self.feed(msg("c2s", {"type": "response.create", "model": "gpt-6-astra", "input": [{"role": "user"}]}),
                  msg("s2c", {"type": "codex.rate_limits", "plan_type": "pro",
                              "rate_limits": {"primary": {"used_percent": 9}, "limit_reached": False}}),
                  msg("s2c", {"type": "response.created", "response": {"id": "resp_a", "model": "gpt-5.6-luna",
                                                                       "status": "in_progress"}}))
        vm = self.wait_vm(lambda v: len(v["live"]["rows"]) == 1)
        row = vm["live"]["rows"][0]
        self.assertEqual((row["requested"], row["served"], row["tone"]), ("gpt-6-astra", "gpt-5.6-luna", "bad"))
        self.assertEqual(vm["live"]["tone"], "bad")
        self.assertIn("Codex called gpt-6-astra, but 1 of 1 responses came from gpt-5.6-luna", plain(vm["live"]["brief"]))
        self.assertNotIn("Plan", plain(vm["live"]["brief"]))  # plan and usage live in Details, not the brief

        self.feed(msg("s2c", {"type": "response.completed", "response": {"id": "resp_a", "model": "gpt-5.6-luna",
                                                                         "status": "completed"}}))
        vm = self.wait_vm(lambda v: v["live"]["rows"] and v["live"]["rows"][0]["status"] == "completed")
        self.assertEqual(len(vm["live"]["rows"]), 1)  # updated in place, not duplicated

        report = self.app.copy_live_report()
        self.assertIn("resp_a", report["text"])

        self.app.stop_live()
        self.assertIsNone(self.app.monitor)
        vm = self.app.build_vm()
        self.assertFalse(vm["live"]["on"])
        self.assertEqual(vm["live"]["status"], gui.STRINGS["en"]["live_stopped"])
        # per the design spec the hero returns to the neutral off state on Stop...
        self.assertEqual(vm["live"]["tone"], "idle")
        # ...while the rows keep the session's verdicts until Clear
        self.assertEqual(vm["live"]["rows"][0]["tone"], "bad")
        self.assertEqual(vm["live"]["rows"][0]["verdict"], "REROUTED")
        self.assertTrue(vm["live"]["canClear"])
        self.app.clear_live()
        vm = self.app.build_vm()
        self.assertEqual(vm["live"]["rows"], [])
        self.assertEqual(vm["live"]["tone"], "idle")

    def test_answer_still_streaming_is_waiting_not_an_error(self):
        # regression: an in_progress response is UNKNOWN, which the aggregator folds into ERROR;
        # the card said "the server sent errors (?)" until the first turn completed
        self.start()
        self.feed(msg("c2s", {"type": "response.create", "model": "gpt-6-astra"}),
                  msg("s2c", {"type": "response.completed", "response": {"id": "resp_w", "model": "gpt-6-astra",
                                                                         "status": "completed"}}),
                  msg("c2s", {"type": "response.create", "model": "gpt-6-astra", "input": [{"role": "user"}]}),
                  msg("s2c", {"type": "response.created", "response": {"id": "resp_t", "model": "gpt-6-astra",
                                                                       "status": "in_progress",
                                                                       "previous_response_id": "resp_w"}}))
        vm = self.wait_vm(lambda v: len(v["live"]["rows"]) == 2)
        self.assertEqual(vm["live"]["tone"], "running")
        self.assertEqual(vm["live"]["head"], self.app.v("liveWaitHead"))
        self.assertIn("Waiting for the answer", vm["live"]["brief"])
        self.assertNotIn("error", vm["live"]["brief"].lower())
        self.feed(msg("s2c", {"type": "response.completed", "response": {"id": "resp_t", "model": "gpt-6-astra",
                                                                         "status": "completed"}}))
        vm = self.wait_vm(lambda v: v["live"]["head"] == self.app.v("liveOkHead"))
        self.assertIn("every response so far (2)", plain(vm["live"]["brief"]))

    def test_codex_exit_ends_the_session_without_losing_messages(self):
        self.start()
        self.feed(msg("c2s", {"type": "response.create", "model": "gpt-6-astra", "input": [{"role": "user"}]}),
                  msg("s2c", {"type": "response.completed", "response": {"id": "resp_b", "model": "gpt-6-astra",
                                                                         "status": "completed",
                                                                         "previous_response_id": "resp_a"}}))
        self.app.monitor.events.put(("codex_exit", 0))
        vm = self.wait_vm(lambda v: not v["live"]["on"])
        self.assertEqual(len(vm["live"]["rows"]), 1)  # the message queued before the exit is kept
        self.assertIn("exited", vm["live"]["status"])
        self.assertIsNone(self.app.monitor)

    def test_start_is_refused_without_codex(self):
        cmc.find_codex = lambda explicit: (None, "not found")
        try:
            self.app.start_live(confirm=False)
            self.assertIsNone(self.app.monitor)
            vm = self.app.build_vm()
            self.assertIn("codex binary not found", vm["live"]["notes"])
        finally:
            assert gui.install_fake_runner()

    def test_check_dialog_skip_does_not_skip_the_live_consent(self):
        # the live dialog explains the proxy and certificate; skipping the check dialog must not skip it
        app = webui.WebApp(lang="en", fake=True, update_check=False, confirm=True)
        try:
            app.request_check()
            app.run_check_confirmed(skip=True)
            end = time.time() + 20
            while app.worker is not None and time.time() < end:
                time.sleep(0.05)
            ask = app.request_live()
            self.assertEqual(ask["mode"], "start")
            self.assertIsNone(app.monitor)
            app.start_live_confirmed(skip=True)
            self.assertIsNotNone(app.monitor)
            app.stop_live()
            self.assertIsNone(app.request_live())  # its own "don't ask again" is remembered
            self.assertIsNotNone(app.monitor)
        finally:
            app.shutdown()

    def test_stop_confirm_path(self):
        self.start()
        ask = self.app.request_live()
        self.assertEqual(ask, {"mode": "stop"})  # a running fake session asks before stopping
        self.app.stop_live_confirmed()
        self.assertIsNone(self.app.monitor)


class FakeWindow:
    """Records evaluate_js calls; an optional delay imitates a busy WebView2 UI thread."""

    def __init__(self, delay: float = 0.0):
        self.calls = []
        self.threads = {}  # script -> the thread that ran it
        self.destroyed = False
        self.delay = delay

    def evaluate_js(self, script):
        self.threads[script] = threading.get_ident()
        if self.delay:
            time.sleep(self.delay)
        self.calls.append(script)

    def destroy(self):
        self.destroyed = True


@unittest.skipUnless(crp.have_crypto(), "cryptography not installed")
class AgentCheck(WebUiBase):
    def setUp(self):
        super().setUp()
        self.app.agent_model = "gpt-6.3-astra"  # not whatever this machine's catalog says
        self.app.fake_step = 0.01
        self.app.set_option("mode", "agents")

    def check(self, *agents):
        self.app.fake_agents = list(agents)
        self.app.start_check(confirm=False)
        c = self.app.build_vm()["check"]
        self.assertEqual((c["phase"], c["tone"], c["canCheck"]), ("running", "running", False))
        return self.wait_vm(lambda v: v["check"]["phase"] == "done", 15)["check"]

    def test_idle_map_shows_what_will_happen(self):
        c = self.app.build_vm()["check"]
        self.assertEqual((c["mode"], c["effort"], c["model"], c["tone"]), ("agents", "persistent", "gpt-6.3-astra", "idle"))
        self.assertEqual([(n["name"], n["tone"]) for n in flat(c["map"])], [("main", "ghost"), ("Sub 1", "ghost"), ("Sub 2", "ghost")])
        self.assertEqual(c["mapCount"], "")
        self.app.set_option("mode", "single")
        self.assertEqual(self.app.build_vm()["check"]["map"], [])

    def test_all_fine(self):
        c = self.check(("first", "gpt-6.3-astra"), ("second", "gpt-6.3-astra"))
        self.assertEqual((c["tone"], c["head"]), ("ok", self.app.v("agOkHead")))
        self.assertEqual([(n["name"], n["tone"]) for n in flat(c["map"])], [("main", "ok"), ("Sub 1 · first", "ok"), ("Sub 2 · second", "ok")])
        self.assertEqual((c["mapCount"], c["rowCount"]), ("1 main + 2 sub-agents", "4 responses"))
        self.app.set_lang("ko")  # agents and answers are counted in different words
        ko = self.app.build_vm()["check"]
        self.assertEqual((ko["mapCount"], ko["rowCount"], ko["map"][0]["count"]), ("메인 1 + 서브에이전트 2", "4번 대답", "2번 대답"))
        self.app.set_lang("en")
        self.assertEqual([r["agent"] for r in c["rows"]], ["main", "Sub 1 · first", "Sub 2 · second", "main"])
        self.assertEqual(len(c["rows"]), 4)
        self.assertIn("all 2 sub-agents", c["brief"])
        self.assertIn("sub-agent test", self.app.copy_report()["text"])
        self.assertFalse(c["canJson"] or c["canLogs"])

    def test_rerouted_sub_agent(self):
        c = self.check(("first", "gpt-6.3-astra"), ("second", "gpt-5.6-luna"))
        self.assertEqual((c["tone"], c["head"]), ("bad", self.app.u("badHead")))
        self.assertIn("Sub 2 · second called gpt-6.3-astra, but gpt-5.6-luna answered instead! (1 of 4", plain(c["brief"]))
        self.assertEqual([n["tone"] for n in flat(c["map"])], ["ok", "ok", "bad"])
        self.app.set_option("mode", "single")  # the other mode has its own result
        self.assertEqual(self.app.build_vm()["check"]["phase"], "idle")

    def test_review_of_the_responses(self):
        c = self.check(("first", "gpt-6.3-astra"), ("second", "gpt-6.3-astra"))
        said = [(r["tone"], plain(r["text"])) for r in c["review"]]
        self.assertEqual([t for t, _s in said], ["ok", "info", "info"])
        self.assertIn("All responses (4)", said[0][1])
        self.assertEqual(said[1][1], "Who answered: main 2 responses (#1, #4), Sub 1 · first 1 response (#2), "
                                     "Sub 2 · second 1 response (#3)")
        c = self.check(("first", "gpt-6.3-astra"), ("second", "gpt-5.6-luna"))
        said = [(r["tone"], plain(r["text"])) for r in c["review"]]
        self.assertEqual(said[0], ("bad", "Rerouted: 1 (#3). Sub 2 · second called gpt-6.3-astra, but gpt-5.6-luna answered."))
        self.assertEqual(said[1][0], "ok")
        self.assertIn("other responses (3)", said[1][1])
        self.app.set_lang("ko")
        self.assertIn("바꿔치기 1번 (#3)", plain(self.app.build_vm()["check"]["review"][0]["text"]))

    def test_review_never_calls_an_unfinished_response_fine(self):
        agg = live.LiveAggregator()

        def feed(direction, obj, conn):
            agg.feed(crp.WsMessage(direction, json.dumps(obj), 0.0, conn))

        def ask(agent, model, conn):
            feed("c2s", {"type": "response.create", "model": model, "input": [{"role": "user"}], "client_metadata": {
                "x-codex-turn-metadata": json.dumps({"agent_name": agent})}}, conn)

        self.assertEqual(self.app._review(agg, True), [])
        ask("/root", "gpt-6.3-astra", 1)
        feed("s2c", {"type": "response.completed", "response": {"id": "r1", "model": "gpt-6.3-astra", "status": "completed"}}, 1)
        ask("/root/a", "gpt-5.6-luna", 2)  # Codex picked another model for it
        feed("s2c", {"type": "response.created", "response": {"id": "r2", "model": "gpt-5.6-luna", "status": "in_progress"}}, 2)
        running, ended = self.app._review(agg, True), self.app._review(agg, False)
        self.assertEqual([r["tone"] for r in running], ["ok", "wait", "info", "info"])
        self.assertIn("So far", running[0]["text"])
        self.assertIn("not a reroute", running[-1]["text"])
        self.assertEqual([r["tone"] for r in ended], ["ok", "warn", "info", "info"])
        self.assertIn("The other responses (1)", ended[0]["text"])
        self.assertIn("(#2)", ended[1]["text"])

    def test_line_numbers_are_joined(self):
        self.assertEqual(webui._row_list([8, 1, 2, 3, 5, 7]), "#1–3, #5, #7–8")

    def test_no_sub_agent_is_not_ok(self):
        c = self.check()
        self.assertEqual((c["tone"], c["head"], c["mapCount"]), ("warn", self.app.v("agNoneHead"), "1 main"))
        self.assertEqual([(n["tone"], n["count"]) for n in flat(c["map"])[1:]], [("ghost", "never appeared")] * 2)

    def test_cancel_and_mode_lock_while_running(self):
        self.app.fake_step = 5
        self.app.start_check(confirm=False)
        self.app.set_option("mode", "single")
        self.assertEqual(self.app.mode, "agents")
        self.app.cancel_check()
        c = self.wait_vm(lambda v: v["check"]["phase"] == "done")["check"]
        self.assertEqual((c["tone"], c["head"]), ("idle", self.app.u("cancelledHead")))
        self.wait_vm(lambda v: self.app.worker is None)

    def test_dialog_warns_about_the_cost_and_is_remembered_apart(self):
        app = webui.WebApp(lang="ko", fake=True, update_check=False, confirm=True)
        app.fake_step = 0.01
        try:
            app.set_option("mode", "agents")
            ask = app.request_check()
            self.assertIn("몇 배", ask["body"])
            self.assertIn("127.0.0.1", ask["body"])
            self.assertIsNone(app.worker)
            app.run_check_confirmed(skip=True)
            self.assertTrue(app.settings.get("skip_confirm_agents"))
            self.assertFalse(app.settings.get("skip_confirm"))
            app.set_option("mode", "single")
        finally:
            app.shutdown()

    def test_missing_codex_is_explained(self):
        orig, cmc.find_codex = cmc.find_codex, lambda explicit: (None, "nowhere")
        try:
            self.app.start_check(confirm=False)
        finally:
            cmc.find_codex = orig
        c = self.app.build_vm()["check"]
        self.assertEqual((c["tone"], c["head"]), ("warn", self.app.v("fatalHead")))
        self.assertIn("codex binary not found", c["details"])

    def test_model_comes_from_the_catalog(self):
        orig = webui.catalog_efforts
        try:
            webui.catalog_efforts = lambda excluded=(): {"a": ["low"], "b": ["persistent"], "c": ["persistent"]}
            self.assertEqual([webui.persistent_model(m) for m in ("c", "a", None)], ["c", "b", "b"])
            webui.catalog_efforts = lambda excluded=(): {}
            self.assertEqual(webui.persistent_model("x"), "gpt-6.3-astra")
        finally:
            webui.catalog_efforts = orig


class Regressions(WebUiBase):
    def wait_calls(self, win, pred, seconds=3.0):
        end = time.time() + seconds
        while time.time() < end:
            if pred(win.calls):
                return
            time.sleep(0.02)
        self.fail(f"expected evaluate_js call never arrived; got {win.calls!r}")

    def test_file_dialog_filters_are_valid_for_pywebview(self):
        # regression: a bare "codex" pattern raised ValueError inside pywebview, so the
        # codex picker silently did nothing on Windows
        webview_util = __import__("webview.util", fromlist=["parse_file_type"])
        for filt in ("codex (*.exe;*.cmd)", "All files (*.*)", "JSON (*.json)"):
            webview_util.parse_file_type(filt)  # raises on an invalid filter

    def test_push_never_blocks_the_caller(self):
        # regression: workers used to call evaluate_js directly (Control.Invoke), which could
        # deadlock against a closing window; push() must only signal the pusher thread
        win = FakeWindow(delay=0.4)
        self.app.window = win
        t0 = time.time()
        self.app.push()
        self.assertLess(time.time() - t0, 0.2)
        self.wait_calls(win, lambda c: any("window.render" in s for s in c))

    @unittest.skipUnless(crp.have_crypto(), "cryptography not installed")
    def test_on_closing_defers_the_confirm_and_never_evaluates_js_inline(self):
        # regression: on_closing ran evaluate_js on the UI thread it was blocking (deadlock)
        win = FakeWindow()
        self.app.window = win
        self.app.start_live(confirm=False)
        self.assertIsNotNone(self.app.monitor)
        t0 = time.time()
        keep_open = self.app.on_closing()
        self.assertLess(time.time() - t0, 0.5)
        self.assertFalse(keep_open)
        self.wait_calls(win, lambda c: any("showStopConfirm" in s for s in c))
        asked_on = [thread for script, thread in win.threads.items() if "showStopConfirm" in script]
        self.assertNotIn(threading.get_ident(), asked_on)  # not called inline
        self.app.confirm_close()
        self.assertIsNone(self.app.monitor)
        self.assertTrue(win.destroyed)

    def test_update_hint_does_not_mask_the_run_status(self):
        # regression: a pip/manual update hint stayed in the status line forever
        self.app.update_status = "NEW version hint"
        self.app.start_check(confirm=False)
        self.assertNotIn("hint", self.app.build_vm()["check"]["status"])
        self.wait_done()
        self.assertNotIn("hint", self.app.build_vm()["check"]["status"])

    def test_custom_model_slug_is_accepted(self):
        # the tkinter combobox allowed free-text models; the web UI keeps that via the
        # "type a model" prompt -> set_option
        self.app.set_option("model", "gpt-experimental-unlisted")
        self.assertEqual(self.app.build_vm()["check"]["model"], "gpt-experimental-unlisted")
        self.assertEqual(self.app.options().models, ["gpt-experimental-unlisted"])
        self.assertIn("__custom__", webui.PAGE)

    def test_check_rows_carry_the_exact_verdict(self):
        # the verdict word (not just a colour) must stay readable per row
        self.app.start_check(confirm=False)
        self.wait_done()
        rows = self.app.build_vm()["check"]["rows"]
        self.assertTrue(all(r["verdict"] == "REROUTED" for r in rows))

    def test_page_loads_no_external_resources(self):
        # regression: the page fetched Google Fonts on every launch, contradicting the
        # README's "no network calls of its own" promise
        page = webui.build_page()
        self.assertNotIn("googleapis.com", page)
        self.assertNotIn("gstatic.com", page)
        self.assertNotIn("http://", page.split("<body>")[0])
        self.assertIn("data:font/woff2;base64,", page)
        # Korean text uses NanumSquareRound with real weights (a single heavy weight made the
        # browser fake bold on every label, which read poorly)
        for weight in (400, 700, 800):
            self.assertIn('font-family: "NanumSquareRound"; font-style: normal; font-weight: %d;' % weight, page)
        self.assertNotIn('"Jua"', page)
        self.assertNotIn("__FONT_", page)  # every font token was replaced

    def test_font_licenses_ship_with_the_fonts(self):
        import codex_routing_fonts as f
        for name in ("Fredoka", "NanumSquareRound", "JetBrains Mono", "SIL OPEN FONT LICENSE Version 1.1"):
            self.assertIn(name, f.FONT_LICENSES)
        on_disk = (ROOT / "docs" / "FONT-LICENSES.txt").read_text(encoding="utf-8")
        self.assertEqual(on_disk, f.FONT_LICENSES)


USAGE_WORDS = ("Plan", "plan", "usage", "%", "플랜", "사용량", "한도", "요금제")
STALE_CONTROLS = ("Codex...", "Codex…", "Open log folder", "로그 폴더 열기", "banner", "배너", "Working folder",
                  "Copy live report", "라이브 보고서 복사", "Help >", "도움말 >", "Codex 설정", "bottom right",
                  "오른쪽 아래", "Briefing", "브리핑")


class WebWording(WebUiBase):
    """The web window's own words (codex_routing_webtext)."""

    def check_as(self, model: str, lang: str) -> dict:
        self.app.set_lang(lang)
        self.app.set_option("model", model)
        self.app.start_check(confirm=False)
        self.wait_done()
        return self.app.build_vm()["check"]

    def test_brief_names_the_called_and_answering_model_only(self):
        # the user asked for: "called X, Y answered", without plan / usage talk
        for lang, called, answered in (("en", "You called gpt-6-astra", "gpt-5.6-luna answered"),
                                       ("ko", "gpt-6-astra 모델을 불렀는데", "gpt-5.6-luna 모델이 대답했어요")):
            c = self.check_as("gpt-6-astra", lang)
            self.assertIn(called, plain(c["brief"]))
            self.assertIn(answered, plain(c["brief"]))
            for word in USAGE_WORDS:
                self.assertNotIn(word, c["brief"], (lang, word))
        self.assertIn("plan=pro", c["details"])  # the figures are still one click away

    def test_ok_brief_and_headline(self):
        c = self.check_as("gpt-6-astra", "ko")
        for p in self.app.result.probes:  # turn the fixture into a clean run
            for r in p.responses:
                r.model, r.models_seen = p.requested, [p.requested]
        self.app.result.overall = "OK"
        c = self.app.build_vm()["check"]
        # "모델이" instead of a particle glued to the model name (sol가 / astra가 would be wrong half the time)
        self.assertEqual(c["head"], "정상! gpt-6-astra 모델이 대답했어요")
        self.assertIn("gpt-6-astra 모델을 불렀고", plain(c["brief"]))
        for word in USAGE_WORDS:
            self.assertNotIn(word, c["brief"])

    def test_router_style_model_name_is_checked_without_the_prefix(self):
        # users typed "openai/gpt-6-astra"; the server refused it and the window looked broken
        c = self.check_as("openai/gpt-6-astra", "ko")
        self.assertIn("gpt-6-astra 모델을 불렀는데", plain(c["brief"]))
        self.assertNotIn("openai/", plain(c["brief"]))
        self.assertEqual(c["tone"], "bad")  # the astra fixture: a real substitution, not a refusal
        self.assertIn("requested as openai/gpt-6-astra", c["details"])

    def test_no_verdict_text_talks_about_plan_or_usage(self):
        import codex_routing_webtext as wt
        for lang in ("ko", "en"):
            for key, text in wt.VERDICT[lang].items():
                for word in USAGE_WORDS:
                    self.assertNotIn(word, text, (lang, key, word))

    def test_check_dialog_mentions_the_repeat_count(self):
        app = webui.WebApp(lang="ko", fake=True, update_check=False, confirm=True)
        try:
            self.assertNotIn("반복", app.request_check()["body"])
            app.set_option("repeat", "3")
            self.assertIn("3번 보내요", app.request_check()["body"])
        finally:
            app.shutdown()

    def test_both_languages_have_the_same_keys_and_placeholders(self):
        import string
        import codex_routing_webtext as wt

        def fields(text):
            return {f for _, f, _, _ in string.Formatter().parse(text) if f}

        for table in (wt.TEXT, wt.VERDICT):
            self.assertEqual(set(table["ko"]), set(table["en"]))
            for key in table["ko"]:
                self.assertEqual(fields(table["ko"][key]), fields(table["en"][key]), key)
        for key in wt.TEXT["en"]:  # every override replaces a key the shared table really has
            self.assertIn(key, gui.STRINGS["en"], key)

    def test_help_pages_are_well_formed_and_describe_this_window(self):
        import codex_routing_webtext as wt
        for lang in ("ko", "en"):
            pages = wt.HELP[lang]
            for kind in ("usage", "terms"):
                self.assertTrue(pages[kind])
                for sec in pages[kind]:
                    self.assertTrue(sec["icon"] and sec["title"] and sec["items"], sec)
                    for item in sec["items"]:
                        if isinstance(item, dict):
                            self.assertTrue(item.get("text"))
                            self.assertTrue(item.get("term") or item.get("chip"))
                            if "chip" in item:
                                self.assertIn(item["tone"], ("ok", "bad", "warn", "idle"))
            self.assertTrue(pages["guide"]["items"] and pages["guide"]["ok"] and pages["guide"]["skip"])
            self.assertTrue(pages["about"]["lead"] and pages["about"]["repo"])
            blob = json.dumps([pages, wt.TEXT[lang], wt.VERDICT[lang]], ensure_ascii=False)
            for stale in STALE_CONTROLS:
                self.assertNotIn(stale, blob, (lang, stale))
            self.assertEqual(blob.count("`") % 2, 0, lang)  # every code chip is closed
        helps = self.app.init()["helps"]
        self.assertEqual(helps["en"]["about"]["version"], cmc.__version__)
        self.assertIn("usage", helps["ko"])

    def test_live_guide_explains_codex_side_requests(self):
        # Codex sends its own requests to a smaller model (conversation title and similar chores) at
        # the start of a session; users read that ok line as a reroute unless the guide says so. The
        # model varies: gpt-5.6-luna in September 2026, gpt-5.6-terra beside gpt-6.1-sol in October.
        import codex_routing_webtext as wt
        for lang in ("ko", "en"):
            guide = json.dumps(wt.HELP[lang]["guide"], ensure_ascii=False)
            self.assertIn("gpt-5.6-luna → gpt-5.6-luna", guide, lang)
            self.assertIn("gpt-5.6-terra", guide, lang)
        for lang in ("en", "ko"):
            for slug in ("gpt-5.6-luna", "gpt-5.6-terra"):
                self.assertIn(slug, gui.STRINGS[lang]["guide_body"], lang)

    def test_model_names_are_bold_in_the_brief(self):
        c = self.check_as("gpt-6-astra", "en")
        self.assertIn("**gpt-6-astra**", c["brief"])
        self.assertIn("**gpt-5.6-luna**", c["brief"])
        self.assertIn('$("c-brief").innerHTML = md(c.brief)', webui.PAGE)  # escaped before the markers

    def test_page_renders_help_as_cards(self):
        page = webui.build_page()
        for anchor in ("function helpSections", "function guideSteps", "function aboutPage", ".hsec", ".gstep"):
            self.assertIn(anchor, page)
        # regression: a text selection dragged out of the Help card closed Help, and the backdrop
        # handler outlived Help into the next dialog
        self.assertIn("downOnBackdrop && e.target === ov", page)
        self.assertEqual(page.count("resetOverlay();"), 4)  # closeOverlay, confirm, prompt, guide
        self.assertNotIn("mbody mono", page)  # the old plain-text help block is gone


class ModelCatalog(WebUiBase):
    """Reasoning-effort choices follow Codex's own catalog (models_cache.json): GPT-6 Sol/Luna
    brought max (and Sol ultra), GPT-5.5 stops at xhigh."""
    LEVELS = ("low", "medium", "high", "xhigh", "max", "ultra", "persistent")

    def app_with_catalog(self, models, raw=None):
        d = pathlib.Path(tempfile.mkdtemp())
        (d / "models_cache.json").write_text(raw if raw is not None else json.dumps({"models": models}),
                                             encoding="utf-8")
        old = os.environ.get("CODEX_HOME")
        os.environ["CODEX_HOME"] = str(d)
        try:
            return webui.WebApp(lang="en", fake=True, update_check=False, confirm=False)
        finally:
            if old is None:
                del os.environ["CODEX_HOME"]
            else:
                os.environ["CODEX_HOME"] = old

    def model(self, slug, levels):
        return {"slug": slug, "visibility": "list",
                "supported_reasoning_levels": [{"effort": e, "description": ""} for e in levels]}

    def test_efforts_follow_the_model_and_never_offer_ultra_or_persistent(self):
        app = self.app_with_catalog([self.model("gpt-6-sol", self.LEVELS), self.model("gpt-5.5", self.LEVELS[:4])])
        try:
            self.assertEqual(app.efforts_for("gpt-6-sol"), ["low", "medium", "high", "xhigh", "max"])
            self.assertEqual(app.efforts_for("gpt-5.5"), ["low", "medium", "high", "xhigh"])
            self.assertEqual(app.efforts_for("openai/gpt-6-sol"), app.efforts_for("gpt-6-sol"))
            self.assertEqual(app.efforts_for("gpt-7-preview"), list(webui.EFFORTS))  # not in the catalog
            app.set_option("model", "gpt-6-sol")
            app.set_option("effort", "ultra")  # sub-agents at max: never for a probe
            self.assertEqual(app.opt["effort"], "low")
            app.set_option("effort", "persistent")  # keeps working on a long task: never for a probe
            self.assertEqual(app.opt["effort"], "low")
            app.set_option("effort", "max")
            self.assertEqual(app.build_vm()["check"]["effort"], "max")
            self.assertIn("max", app.build_vm()["check"]["efforts"])
            app.set_option("model", "gpt-5.5")  # no max there: back to low
            self.assertEqual(app.opt["effort"], "low")
            self.assertEqual(app.options().effort, "low")
        finally:
            app.shutdown()

    def test_unreadable_catalog_falls_back_to_the_classic_four(self):
        app = self.app_with_catalog(None, raw="{not json")
        try:
            self.assertEqual(app.model_efforts, {})
            self.assertEqual(app.efforts_for("gpt-6-sol"), list(webui.EFFORTS))
        finally:
            app.shutdown()

    def test_page_rebuilds_the_effort_choices(self):
        self.assertIn('eff.dataset.key !== effKey', webui.PAGE)

    def test_builtin_model_list_has_the_current_catalog_models(self):
        # Codex's listed models as of 2026-12-21 in catalog order, with gpt-6.3-astra, the default,
        # first; the hidden gpt-reserve and codex-auto-review are left out.
        self.assertEqual(gui.FALLBACK_MODELS, ["gpt-6.3-astra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.1-terra",
                                               "gpt-6.1-sol", "gpt-6-astra", "gpt-6-sol", "gpt-6-luna",
                                               "gpt-5.6-sol", "gpt-5.6-terra", "gpt-5.6-luna"])

    def test_builtin_default_is_codex_most_capable_model(self):
        self.assertEqual(cmc.FALLBACK_MODEL, "gpt-6.3-astra")
        self.assertEqual(gui.FALLBACK_MODELS[0], cmc.FALLBACK_MODEL)

    def test_window_without_config_or_catalog_defaults_to_the_terminal_default(self):
        d = pathlib.Path(tempfile.mkdtemp())  # no config.toml, no models_cache.json
        old = os.environ.get("CODEX_HOME")
        os.environ["CODEX_HOME"] = str(d)
        try:
            app = webui.WebApp(lang="en", fake=True, update_check=False, confirm=False)
        finally:
            if old is None:
                del os.environ["CODEX_HOME"]
            else:
                os.environ["CODEX_HOME"] = old
        try:
            self.assertEqual(app.models, gui.FALLBACK_MODELS)
            self.assertEqual(app.opt["model"], cmc.FALLBACK_MODEL)
        finally:
            app.shutdown()


EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


class MascotPictures(WebUiBase):
    """The verdict card shows the detective's mood, and her idle loop while nothing is decided."""

    def test_verdict_card_pictures_are_webp_moods_and_the_loop(self):
        hero = self.app.init()["hero"]
        self.assertEqual(set(hero), {"anim", "ok", "bad", "warn"})
        for key, uri in hero.items():
            self.assertTrue(uri.startswith("data:image/webp;base64,") and len(uri) > 1000, key)
        self.assertEqual(len(set(hero.values())), 4)  # four different pictures

    def test_png_and_webp_data_uris_name_their_type(self):
        self.assertTrue(webui._data_uri("mascot_256").startswith("data:image/png;base64,iVBOR"))
        self.assertTrue(webui._data_uri("mascot_anim").startswith("data:image/webp;base64,UklGR"))

    def test_the_loop_is_animated(self):
        data = base64.b64decode(assets.IMAGES["mascot_anim"])
        self.assertEqual(data[8:12], b"WEBP")
        self.assertIn(b"ANIM", data[:64])  # an animated WebP has an ANIM chunk right after VP8X

    def test_tkinter_window_still_has_its_png_pictures(self):
        for key in ("mascot_72", "mascot_96", "mood_ok_56", "mood_rerouted_56", "mood_idle_56", "mood_error_56"):
            self.assertTrue(assets.IMAGES[key].startswith("iVBOR"), key)  # Tk reads PNG, not WebP

    def test_readme_copies_match_the_program(self):
        root = pathlib.Path(__file__).resolve().parent.parent
        if importlib.util.find_spec("PIL") is None:
            self.skipTest("tools/make_assets.py needs Pillow, which only the art tools use")
        spec = importlib.util.spec_from_file_location("make_assets", root / "tools" / "make_assets.py")
        make_assets = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(make_assets)  # the list of copies it writes
        copies = dict(make_assets.COPIES, **{"art/source/mascot_anim.webp": "mascot_anim"})
        self.assertGreaterEqual(len(copies), 5)
        for path, key in copies.items():
            self.assertEqual((root / path).read_bytes(), base64.b64decode(assets.IMAGES[key]), path)
        for readme in ("README.md", "README.ko.md", "README.zh-CN.md"):
            text = (root / readme).read_text(encoding="utf-8")
            self.assertIn('src="art/source/mascot_anim.webp"', text)
            self.assertIn('srcset="docs/mascot.png"', text)

    def guard_scene(self, script, *flags):
        """Run `script` in the real page; each look() notes who has the main place (inspector or the lookout's
        mood), whether the film is on, and both bubbles."""
        data = self.app.init()
        self.assertEqual(sorted(data["buddy"]), ["bad", "idle", "ok", "run", "warn"])
        self.assertEqual(len(set(data["buddy"].values())), 5)  # five different pictures
        bad = dict(data["vm"], live=dict(data["vm"]["live"], buddy="bad", tone="bad"))
        after = ("const got = [], el = (id) => document.getElementById(id), wait = (ms) => new Promise((r) => setTimeout(r, ms));"
                 "const line = (id) => el(id).classList.contains('on') ? el(id).textContent : '';"
                 "const look = () => { const src = document.querySelector('#l-hero .mascot').src;"
                 "got.push([Object.keys(BUDDY_SRC).find((k) => BUDDY_SRC[k] === src) || 'inspector',"
                 "el('guard').classList.contains('hidden') ? 'still' : 'film', line('l-say'), line('buddy-say')].join('|')); };"
                 "const BAD = " + json.dumps(bad) + ";"
                 "(async () => { " + script + " document.title = 'SCENE:' + got.join(';'); })();")
        with tempfile.TemporaryDirectory() as tmp:
            page = pathlib.Path(tmp) / "page.html"
            page.write_text(webui.preview_page(dict(data, showGuide=False), after), encoding="utf-8")
            out = subprocess.run([EDGE, *flags, "--headless=new", "--disable-gpu", "--virtual-time-budget=30000",
                                  f"--user-data-dir={pathlib.Path(tmp) / 'edge'}", "--dump-dom", page.as_uri()],
                                 capture_output=True, timeout=90).stdout.decode("utf-8", "replace")
        found = re.search(r"<title>SCENE:(.*?)</title>", out)
        self.assertIsNotNone(found, "the page did not render")
        return found.group(1).split(";")

    @unittest.skipUnless(os.path.exists(EDGE), "needs Microsoft Edge")
    def test_lookout_takes_the_inspectors_place_on_the_live_tab(self):
        w = webui.UI["en"]
        self.assertEqual(self.guard_scene(
            "look(); selectTab('live'); await wait(1300); look(); await wait(1200); look(); await wait(1330); look();"
            "got.push('sparks ' + el('clap').children.length); await wait(400); got.push('sparks ' + el('clap').children.length);"
            "await wait(2600); look(); render(BAD); await wait(400); look();"
            "selectTab('check'); selectTab('live'); await wait(7000); look();"), [
            "inspector|still||",
            f"inspector|film||{w['buddyHi']}",  # she volunteers...
            f"inspector|film|{w['buddyYes']}|{w['buddyHi']}",  # ...the inspector agrees...
            "inspector|film||", "sparks 0", "sparks 18",  # ...they clap hands and swap...
            f"idle|still|{w['buddyDuty']}|",  # ...and has the place
            f"bad|still|{w['buddyBad']}|",  # from now on she shows the session's mood
            "bad|still||"])  # and the scene does not play again

    @unittest.skipUnless(os.path.exists(EDGE), "needs Microsoft Edge")
    def test_change_of_guard_never_stands_in_the_way(self):
        w = webui.UI["en"]
        self.assertEqual(self.guard_scene(
            "selectTab('live'); await wait(1300); render(BAD); await wait(400); look(); await wait(5000); look();"),
            [f"bad|still|{w['buddyBad']}|", "bad|still||"])  # monitoring goes first
        self.assertEqual(self.guard_scene(
            "crd.guidePending = true; selectTab('live'); await wait(3000); look(); closeOverlay(); await wait(1300); look();"
            "selectTab('check'); await wait(400); look();"),
            ["inspector|still||", f"inspector|film||{w['buddyHi']}", "idle|still||"])  # after the first-time guide
        self.assertEqual(self.guard_scene("crd.vm = BAD; selectTab('live'); await wait(1300); look();"),
                         [f"bad|still|{w['buddyBad']}|"])  # a window that opens with news skips the hello
        self.assertEqual(self.guard_scene("selectTab('live'); await wait(400); look();", "--force-prefers-reduced-motion"),
                         [f"idle|still|{w['buddyHi']}|"])  # no scene when motion is turned down

    @unittest.skipUnless(os.path.exists(EDGE) and crp.have_crypto(), "needs Microsoft Edge and cryptography")
    def test_sub_agent_check_keeps_the_single_responses_folded(self):
        # eight similar lines looked like eight agents; the map is the answer, the list only opens on a click
        data = self.app.init()
        self.app.agent_model, self.app.fake_step = "gpt-6.3-astra", 0.01
        single = self.app.build_vm()
        self.app.set_option("mode", "agents")
        idle = self.app.build_vm()
        self.app.start_check(confirm=False)
        done = self.wait_vm(lambda v: v["check"]["phase"] == "done", 15)
        after = ("const seen = () => ['c-card', 'c-review', 'c-rows', 'c-empty', 'c-mapcard'].map((id) => "
                 "document.getElementById(id).offsetHeight ? 1 : 0).join('');"
                 "const got = []; const click = () => document.getElementById('c-fold').click();"
                 f"render({json.dumps(single)}); got.push(seen()); render({json.dumps(idle)}); got.push(seen());"
                 f"render({json.dumps(done)}); got.push(seen()); click(); got.push(seen()); click(); got.push(seen());"
                 "document.title = 'SEEN:' + got.join('_');")
        with tempfile.TemporaryDirectory() as tmp:
            page = pathlib.Path(tmp) / "page.html"
            page.write_text(webui.preview_page(dict(data, vm=single, showGuide=False), after), encoding="utf-8")
            out = subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--virtual-time-budget=5000",
                                  f"--user-data-dir={pathlib.Path(tmp) / 'edge'}", "--dump-dom", page.as_uri()],
                                 capture_output=True, timeout=90).stdout.decode("utf-8", "replace")
        found = re.search(r"<title>SEEN:([01_]+)</title>", out)
        self.assertIsNotNone(found, "the page did not render")
        # card, review, rows, empty note, map:  one model | before | finished | opened | folded again
        self.assertEqual(found.group(1).split("_"), ["10010", "00001", "10001", "11101", "10001"])

    def card_picture(self, tone=None, reduce_motion=False):
        """Which picture the check card shows, from the real page in headless Edge."""
        data = self.app.init()
        if tone:
            data["vm"]["check"]["tone"] = tone
        names = ("{anim: MASCOT_ANIM_SRC, still: MASCOT_SRC, ok: HERO_SRC.ok, bad: HERO_SRC.bad, "
                 "warn: HERO_SRC.warn}")
        after = ("const src = document.querySelector('#c-hero .mascot').src; document.title = 'PIC:' + "
                 "(Object.entries(" + names + ").find(([k, v]) => v === src) || ['other'])[0];")
        with tempfile.TemporaryDirectory() as tmp:
            page = pathlib.Path(tmp) / "page.html"
            page.write_text(webui.preview_page(dict(data, showGuide=False), after), encoding="utf-8")
            args = [EDGE, "--headless=new", "--disable-gpu", "--virtual-time-budget=5000",
                    f"--user-data-dir={pathlib.Path(tmp) / 'edge'}", "--dump-dom", page.as_uri()]
            if reduce_motion:
                args.insert(1, "--force-prefers-reduced-motion")
            out = subprocess.run(args, capture_output=True, timeout=90).stdout.decode("utf-8", "replace")
        found = re.search(r"<title>PIC:(\w+)</title>", out)
        self.assertIsNotNone(found, "the page did not render")
        return found.group(1)

    @unittest.skipUnless(os.path.exists(EDGE), "needs Microsoft Edge")
    def test_card_moves_while_idle_and_shows_the_mood_of_a_verdict(self):
        self.assertEqual(self.card_picture(), "anim")
        self.assertEqual(self.card_picture("running"), "anim")
        self.assertEqual(self.card_picture("ok"), "ok")
        self.assertEqual(self.card_picture("bad"), "bad")
        self.assertEqual(self.card_picture("warn"), "warn")

    @unittest.skipUnless(os.path.exists(EDGE), "needs Microsoft Edge")
    def test_card_holds_still_when_motion_is_turned_down(self):
        self.assertEqual(self.card_picture(reduce_motion=True), "still")
        self.assertEqual(self.card_picture("bad", reduce_motion=True), "bad")
        self.assertIn("@media (prefers-reduced-motion: reduce)", webui.PAGE)  # the page's own motion too


if __name__ == "__main__":
    unittest.main()
