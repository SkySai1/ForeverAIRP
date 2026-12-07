import os
import tempfile
import unittest
from pathlib import Path

from foreverairp.intake import ChatLog, Inbox, parse_chat
from foreverairp.wire import pack, unpack
from support import incoming


class IntakeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "WoWChatLog.txt"

    def append(self, data):
        with self.path.open("ab") as stream:
            stream.write(data)

    def test_existing_history_is_skipped_and_new_lines_arrive_in_order(self):
        self.append(b"Old says: history\n")
        tail = ChatLog(self.path)
        self.append(b"12/7 12:20:24.053  Bob says: first\r\n12/7 12:20:25.123  To Carol: second\r\n")
        rows = tail.read_new()
        self.assertEqual([(r.channel, r.author, r.text) for r in rows],
                         [("SAY", "Bob", "first"), ("WHISPER_OUT", "Carol", "second")])
        self.assertEqual(tail.read_new(), [])

    def test_partial_utf8_is_completed_on_the_next_poll(self):
        tail = ChatLog(self.path)
        raw = "12/7 14:01:02.003  Ира говорит: Привет 🐉".encode()
        self.append(raw[:-2])
        self.assertEqual(tail.read_new(), [])
        self.append(raw[-2:] + b"\n")
        row, = tail.read_new()
        self.assertEqual((row.text, row.author), ("Привет 🐉", "Ира"))

    def test_attach_in_an_old_partial_line_discards_its_remainder(self):
        self.append(b"Old says: ")
        tail = ChatLog(self.path)
        self.append(b"Other says: fragment\n[Guild] [New]: current\n")
        row, = tail.read_new()
        self.assertEqual((row.channel, row.text), ("GUILD", "current"))

    def test_rotated_and_truncated_files_are_read_from_the_beginning(self):
        tail = ChatLog(self.path)
        line = b"Bob whispers: hi\n"
        self.append(line)
        first, = tail.read_new()
        os.replace(self.path, self.path.with_suffix(".old"))
        self.append(line)
        second, = tail.read_new()
        self.path.write_bytes(b"Al says: x\n")
        third, = tail.read_new()
        self.assertEqual([r.text for r in (first, second, third)], ["hi", "hi", "x"])
        self.assertEqual(len({first.id, second.id, third.id}), 3)

    def test_creation_after_attachment_and_identical_lines_have_distinct_ids(self):
        tail = ChatLog(self.path)
        self.assertEqual(tail.read_new(), [])
        self.append(b"Bob says: same\n" * 2)
        first, second = tail.read_new()
        self.assertNotEqual(first.id, second.id)
        self.assertEqual(unpack(pack([first, second])), [first, second])

    def test_long_corrupt_and_system_lines_do_not_hide_next_valid_message(self):
        tail = ChatLog(self.path)
        self.append(b"X says: " + b"a" * 17000 + b"\nX says: \xff\nYou receive loot.\n")
        self.append("12/7/2026 01:02:03.456 |Hchannel:PARTY|h[Группа]|h |Hplayer:Лия|h[Лия]|h: Идём?\n".encode())
        row, = tail.read_new()
        self.assertEqual((row.channel, row.author, row.text), ("PARTY", "Лия", "Идём?"))

    def test_unrecognized_format_is_skipped_and_named_channels_keep_their_name(self):
        self.assertIsNone(parse_chat("12/7 01:02:03 System notice", "x"))
        row = parse_chat("[2. Торговля] [Алиса]: |cffaacc00Куплю|r |Hitem:7|h[Меч]|h", "x")
        self.assertEqual((row.channel, row.text), ("CHANNEL:Торговля", "Куплю [Меч]"))

    def test_packet_replay_and_conflicting_ids_are_atomic(self):
        inbox = Inbox()
        first, second = incoming(), incoming("two", "2")
        self.assertEqual(inbox.add(unpack(pack([first, first]))), [first])
        self.assertEqual(inbox.add([first]), [])
        with self.assertRaises(ValueError):
            inbox.add([second, incoming("changed")])
        self.assertEqual(list(inbox.records.values()), [first])

    def test_packet_rejects_bad_hex_invalid_utf8_and_excess_rows(self):
        for field in ("0", "xy", "ff", "00", "e282"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                unpack("FARP1;C,a,534159,,," + field)
        with self.assertRaises(ValueError):
            pack([incoming()] * 9)
