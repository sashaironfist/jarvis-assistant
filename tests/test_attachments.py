"""Reading attached files. Sample files are made in a temporary folder."""

import tempfile
import unittest
import zipfile
from pathlib import Path

from jarvis import attachments
from jarvis.attachments import Shelf, read

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


class Reading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def file(self, name, data):
        path = self.dir / name
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))
        return path

    def test_text_and_code(self):
        a = read(self.file("list.txt", "eggs\nmilk\n"))
        self.assertEqual((a.kind, a.text, a.note), ("text", "eggs\nmilk\n", "2 lines"))
        self.assertEqual(read(self.file("tool.py", "print(1)\n")).kind, "code")
        self.assertEqual(read(self.file("README", "plain words, no extension\n")).kind, "text")

    def test_old_windows_text_and_utf16(self):
        self.assertEqual(read(self.file("a.txt", "café".encode("cp1252"))).text, "café")
        self.assertEqual(read(self.file("b.txt", "﻿hello".encode("utf-16"))).text.strip("﻿"), "hello")

    def test_web_pages_lose_their_code(self):
        a = read(self.file("p.html", "<html><script>var x</script><h1>Menu</h1><p>Soup &amp; bread</p></html>"))
        self.assertIn("Menu", a.text)
        self.assertIn("Soup & bread", a.text)
        self.assertNotIn("var x", a.text)

    def test_word(self):
        path = self.dir / "letter.docx"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("word/document.xml", f"<w:document {W}><w:body><w:p><w:r><w:t>Hello</w:t></w:r></w:p>"
                       "<w:p><w:r><w:t>Fish &amp; chips</w:t></w:r></w:p></w:body></w:document>")
        self.assertEqual(read(path).text, "Hello\nFish & chips")

    def test_spreadsheet(self):
        path = self.dir / "b.xlsx"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("xl/workbook.xml", '<workbook><sheets><sheet name="Costs" sheetId="1"/></sheets></workbook>')
            z.writestr("xl/sharedStrings.xml", "<sst><si><t>Rent</t></si></sst>")
            z.writestr("xl/worksheets/sheet1.xml", '<worksheet><sheetData><row><c t="s"><v>0</v></c><c><v>950</v></c>'
                       "</row></sheetData></worksheet>")
        a = read(path)
        self.assertEqual((a.text, a.note), ("Sheet: Costs\nRent\t950", "1 sheet"))

    def test_tables_come_with_exact_quick_facts(self):
        a = read(self.file("sales.csv", "month,sales,notes\nJan,\"1,200\",ok\nFeb,950,slow\nMar,1430,best\n"))
        self.assertEqual(a.kind, "table")
        self.assertIn("sales: highest 1,430 (Mar), lowest 950 (Feb), difference 480, total 3,580", a.text)
        self.assertNotIn("notes:", a.text)  # words, not numbers
        self.assertEqual(attachments.table_facts("just one line\n"), "")

    def test_simple_pdf(self):
        pdf = (b"%PDF-1.4\n1 0 obj<</Type/Page>>endobj\n2 0 obj<</Length 40>>stream\n"
               b"BT /F1 12 Tf (Total due: 99) Tj ET\nendstream endobj\n%%EOF")
        text, pages = attachments._pdf_simple(self.file("i.pdf", pdf))
        self.assertEqual((text, pages), ("Total due: 99", 1))

    def test_zip_and_unknown(self):
        path = self.dir / "z.zip"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("inside.txt", "hi")
        self.assertIn("inside.txt", read(path).text)
        a = read(self.file("x.bin", bytes(range(256)) * 4))
        self.assertEqual((a.kind, a.text), ("file", ""))
        self.assertIn("Nothing readable", a.for_prompt(100))

    def test_a_broken_file_never_crashes(self):
        a = read(self.file("broken.docx", b"not really a zip"))
        self.assertIn("couldn't be read", a.note)


class LongFiles(unittest.TestCase):
    def setUp(self):
        text = "".join(f"line {i}: fine\n" for i in range(3000)) + "line 3000: ERROR the disk is full\n"
        self.a = attachments.Attachment("big.log", "text", len(text), text)

    def test_only_the_start_goes_in_the_message(self):
        prompt = self.a.for_prompt(2000)
        self.assertLess(len(prompt), 2400)
        self.assertIn("read_file", prompt)
        self.assertNotIn("ERROR", prompt)

    def test_search_and_parts(self):
        self.assertIn("ERROR the disk is full", self.a.read("disk error"))
        self.assertIn("part 1 of", self.a.read(part=1))
        self.assertIn("Nothing in big.log matches", self.a.read("penguins"))

    def test_shelf_keeps_names_apart(self):
        shelf = Shelf()
        first = shelf.add(attachments.Attachment("a.txt", "text"))
        second = shelf.add(attachments.Attachment("a.txt", "text"))
        self.assertEqual((first.name, second.name), ("a.txt", "a (2).txt"))
        self.assertIs(shelf.find("(2)"), second)


if __name__ == "__main__":
    unittest.main()
