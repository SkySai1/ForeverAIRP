import threading
import tkinter as tk
from dataclasses import replace
from unittest.mock import patch

from foreverairp.clipboard import ClipboardBusy
from foreverairp.transactions import STEPS
from foreverairp.wire import RESULT_MARK, unpack
from support import request, translated
from test_request_gui import RequestGuiCase


class TransactionTests(RequestGuiCase):
    def setUp(self):
        super().setUp()
        self.log = self.app.transactions
        self.tree = self.app.outgoing

    def states(self, key="R-req"):
        return [state for _, state in self.log.rows[key].events]

    def test_idle_ignores_unrelated_clipboard_and_exposes_four_named_steps(self):
        self.clipboard.put("private text")
        self.wait_for(lambda: self.app.exchange.sequence == self.clipboard.version)
        self.assertEqual(self.tree.get_children(), ())
        self.assertEqual(len(self.log.steps), len(STEPS))
        for label, name in zip(self.log.steps, ("Ожидание", "Загрузка", "Перевод", "Доставлено")):
            self.assertIn(name, label.cget("text"))

    def test_provider_in_flight_has_a_row_and_live_details_before_delivery(self):
        gate = threading.Event()
        self.addCleanup(gate.set)
        self.provider.complete.side_effect = lambda *_: gate.wait(4) and self.provider.complete.return_value
        query = request()
        self.clipboard.put(query.packet())
        self.wait_for(lambda: self.log.rows.get("R-req") and self.log.rows["R-req"].state == "translating")
        self.assertEqual(self.states(), ["loading", "queued", "translating"])
        self.log.open("R-req")
        self.assertIn(query.packet(), self.log.details.get("1.0", "end"))
        self.assertTrue(self.log.copy_buttons["result"].instate(["disabled"]))
        gate.set()
        self.wait_for(lambda: self.clipboard.text.startswith(RESULT_MARK))
        self.assertEqual(self.states()[-2:], ["publishing", "delivered"])
        self.assertIn(self.clipboard.text, self.log.details.get("1.0", "end"))
        self.assertIn("Доставлено", self.log.heading.cget("text"))
        self.assertFalse(self.log.copy_buttons["result"].instate(["disabled"]))
        stamps = [time for time, _ in self.log.rows["R-req"].events]
        self.assertEqual(stamps, sorted(stamps))

    def test_malformed_marked_packet_has_diagnostics_and_only_request_can_be_copied(self):
        raw = "FARP2;Q,bad"
        self.clipboard.put(raw)
        self.wait_for(lambda: bool(self.log.rows))
        key, = self.tree.get_children()
        self.assertEqual(self.states(key), ["loading", "failed"])
        self.log.open(key)
        self.assertTrue(self.log.rows[key].error)
        self.assertIn(self.log.rows[key].error, self.log.details.get("1.0", "end"))
        self.assertIn("×", self.log.steps[1].cget("text"))
        with patch.object(self.root, "clipboard_clear"), patch.object(self.root, "clipboard_append") as put:
            self.log.copy_buttons["request"].invoke()
            self.log.copy_buttons["result"].invoke()
        put.assert_called_once_with(raw)
        self.assertEqual(self.log.rows[key].state, "failed")

    def test_locked_or_replaced_clipboard_requires_a_successful_write(self):
        q = request()
        with patch.object(self.clipboard, "replace", side_effect=ClipboardBusy) as write:
            self.clipboard.put(q.packet())
            self.wait_for(lambda: write.call_count > 0)
            self.assertEqual(self.log.rows["R-req"].state, "publishing")
            self.clipboard.put("my other text")
        self.wait_for(lambda: self.log.rows["R-req"].state == "manual")
        self.assertEqual(self.clipboard.text, "my other text")
        self.log.open("R-req")
        with patch.object(self.root, "clipboard_clear", side_effect=tk.TclError("busy")):
            self.log.copy_buttons["result"].invoke()
        self.assertEqual(self.log.rows["R-req"].state, "manual")
        with patch.object(self.root, "clipboard_clear"), patch.object(self.root, "clipboard_append") as put:
            self.log.copy_buttons["result"].invoke()
        put.assert_called_once_with(self.log.rows["R-req"].result)
        self.assertEqual(self.log.rows["R-req"].state, "delivered")

    def test_cached_redelivery_uses_one_row_and_skips_a_second_inference_stage(self):
        q = request()
        first = self.deliver(q)
        self.assertEqual(self.deliver(q), first)
        self.assertEqual(self.tree.get_children(), ("R-req",))
        self.assertEqual(self.states().count("translating"), 1)
        self.assertEqual(self.states().count("delivered"), 2)
        self.assertEqual(self.log.rows["R-req"].result, first.packet())

    def test_id_collision_gets_its_own_error_without_changing_original_packets(self):
        q = request()
        result = self.deliver(q)
        self.clipboard.put(replace(q, original="different text").packet())
        self.wait_for(lambda: len(self.log.rows) == 2)
        original, bad = [self.log.rows[k] for k in self.tree.get_children()]
        self.assertEqual((original.request, original.result, original.state), (q.packet(), result.packet(), "delivered"))
        self.assertEqual((bad.request, bad.state), (self.clipboard.text, "failed"))

    def test_double_click_opens_clicked_row_and_copy_preserves_exact_packet(self):
        self.deliver(request())
        second = request(id="other", source_id="second-line", original="Äé Привет!")
        self.deliver(second)
        self.root.deiconify()
        self.root.update()
        key = "R-other"
        self.tree.selection_set("R-req")
        self.tree.see(key)
        x, y, w, h = self.tree.bbox(key, "#1")
        for moment in (1000, 1100):
            for event in ("<ButtonPress-1>", "<ButtonRelease-1>"):
                self.tree.event_generate(event, x=x + w // 2, y=y + h // 2, time=moment)
        self.root.update_idletasks()
        self.assertEqual(self.log.detail_key, key)
        with patch.object(self.root, "clipboard_clear"), patch.object(self.root, "clipboard_append") as put:
            self.log.copy_buttons["request"].invoke()
            self.log.copy_buttons["result"].invoke()
        self.assertEqual([call.args[0] for call in put.call_args_list], [second.packet(), self.clipboard.text])
        self.log.close()
        self.tree.selection_set("R-req")
        self.log.open_selected()
        self.assertEqual(self.log.detail_key, "R-req")

    def test_legacy_rows_can_still_be_copied_together(self):
        rows = [translated(id="one"), translated(id="two")]
        for row in rows:
            self.app._add_output(row)
        keys = self.tree.get_children()
        self.assertEqual([self.log.rows[k].state for k in keys], ["ready", "ready"])
        self.tree.selection_set(keys)
        with patch.object(self.root, "clipboard_clear"), patch.object(self.root, "clipboard_append") as put:
            self.app.copy()
        self.assertEqual(unpack(put.call_args.args[0], ("T",)), rows)
        self.assertEqual([self.log.rows[k].state for k in keys], ["delivered", "delivered"])
