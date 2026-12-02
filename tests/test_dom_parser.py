"""
Testy jednostkowe defensywnego parsera HTML (DOM Parser) działające w 100% offline.
Weryfikacja odporności na zmiany układu stron Librusa, obsługa fixture'ów oraz przypadków brzegowych.
"""

from pathlib import Path

from librus2mail.dom_parser import (
    parse_announcements_html,
    parse_attendance_html,
    parse_grades_html,
    parse_message_details_html,
    parse_messages_html,
    parse_schedule_html,
    parse_subjects_from_html,
    parse_timetable_html,
    parse_tooltip_kv,
    safe_get_text,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures"


class TestDomParserHelpers:
    """Testy podstawowych funkcji pomocniczych parsera."""

    def test_safe_get_text(self):
        assert safe_get_text(None) == ""
        assert safe_get_text(None, default="brak") == "brak"

    def test_parse_tooltip_kv(self):
        tooltip = (
            "Kategoria: Sprawdzian<br/>"
            "Data: 2026-10-15<br />"
            "Nauczyciel: Jan Kowalski<br>"
            "Waga: 3<br>"
            "Komentarz: <b>Dział 1</b>"
        )
        res = parse_tooltip_kv(tooltip)
        assert res.get("kategoria") == "Sprawdzian"
        assert res.get("data") == "2026-10-15"
        assert res.get("nauczyciel") == "Jan Kowalski"
        assert res.get("waga") == "3"
        assert res.get("komentarz") == "Dział 1"

    def test_parse_tooltip_empty_or_malformed(self):
        assert parse_tooltip_kv(None) == {}
        assert parse_tooltip_kv("") == {}
        assert parse_tooltip_kv("Pojedynczy tekst bez dwukropka") == {}


class TestMessagesParser:
    """Testy parsowania skrzynki wiadomości."""

    def test_parse_messages_fixture(self):
        fixture_html = (FIXTURES_DIR / "messages.html").read_text(encoding="utf-8")
        messages = parse_messages_html(fixture_html, known_messages=set())

        assert len(messages) == 2
        # Najnowsza pierwsza
        m1 = messages[0]
        assert m1.title == "Wycieczka szkolna do teatru"
        assert m1.sender == "Anna Kowalska"
        assert m1.has_attachment is True
        assert m1.is_unread is True
        assert m1.link == "/wiadomosci/szczegoly/101"

        m2 = messages[1]
        assert m2.title == "Informacja o zebraniu rodziców"
        assert m2.sender == "Piotr Nowak"
        assert m2.has_attachment is False

    def test_parse_messages_with_known_set(self):
        fixture_html = (FIXTURES_DIR / "messages.html").read_text(encoding="utf-8")
        # Symulujemy, że wiadomość 2 jest już znana
        known = {"Informacja o zebraniu rodziców2026-10-10 14:15:00Nowak Piotr (Wychowawca)"}
        messages = parse_messages_html(fixture_html, known_messages=known)

        assert messages[0].is_unread is True
        assert messages[1].is_unread is False

    def test_parse_messages_empty_or_broken_html(self):
        assert parse_messages_html("<html><body>Brak wiadomości</body></html>") == []
        assert parse_messages_html("<table><tr><td>Za mało kolumn</td></tr></table>") == []

    def test_extract_message_link_formats(self):
        from bs4 import BeautifulSoup

        from librus2mail.dom_parser import extract_message_link

        # Standardowy link w komórce tematu
        s1 = BeautifulSoup("<td><a href=\"javascript:void(0)\">Nauczyciel</a></td><td><a href=\"/wiadomosci/1/5/3704610/f0\">Temat</a></td>", "html.parser")
        tds1 = s1.find_all("td")
        assert extract_message_link(tds1[0], tds1[1]) == "/wiadomosci/1/5/3704610/f0"

        # Link w wywołaniu javascript:otworz_w_nowym_oknie
        s2 = BeautifulSoup("<td>Nauczyciel</td><td><a href=\"javascript:otworz_w_nowym_oknie('/wiadomosci/1/5/12345', 'wnd', 800, 600)\">Temat</a></td>", "html.parser")
        tds2 = s2.find_all("td")
        assert extract_message_link(tds2[0], tds2[1]) == "/wiadomosci/1/5/12345"

        # Onclick na poziomie wiersza tr
        s3 = BeautifulSoup("<tr onclick=\"window.location.href='/wiadomosci/1/5/99999'\"><td>Nauczyciel</td><td>Temat</td></tr>", "html.parser")
        tr3 = s3.find("tr")
        tds3 = tr3.find_all("td")
        assert extract_message_link(tds3[0], tds3[1], tr3) == "/wiadomosci/1/5/99999"

    def test_parse_messages_dynamic_headers_and_backfill(self):
        # Tabela 6-kolumnowa z nagłówkami thead (np. liceum)
        html = """
        <table class="decorated stretch">
            <thead>
                <tr>
                    <th></th>
                    <th>Status</th>
                    <th>Plik</th>
                    <th>Nadawca</th>
                    <th>Temat</th>
                    <th>Data wysłania</th>
                </tr>
            </thead>
            <tbody>
                <tr>
                    <td><input type="checkbox"></td>
                    <td><img src="/icons/read.png"></td>
                    <td></td>
                    <td>Kowalski Jan (Fizyka)</td>
                    <td><a href="/wiadomosci/1/5/77777">Sprawdzian z optyki</a></td>
                    <td>2026-10-31 10:00:00</td>
                </tr>
            </tbody>
        </table>
        """
        calls = []
        def mock_fetch(link):
            calls.append(link)
            return "Treść sprawdzianu"

        # 1. Nowa wiadomość - pobiera treść
        msgs = parse_messages_html(html, known_messages=set(), fetch_body_fn=mock_fetch)
        assert len(msgs) == 1
        assert msgs[0].title == "Sprawdzian z optyki"
        assert msgs[0].sender == "Jan Kowalski"
        assert msgs[0].link == "/wiadomosci/1/5/77777"
        assert msgs[0].body == "Treść sprawdzianu"
        assert calls == ["/wiadomosci/1/5/77777"]

        # 2. Wiadomość jest w known_messages, ale brak jej w known_messages_with_body (backfill)
        calls.clear()
        known = {msgs[0].id}
        msgs2 = parse_messages_html(
            html,
            known_messages=known,
            fetch_body_fn=mock_fetch,
            known_messages_with_body=set(),  # puste -> wymaga backfillu treści
        )
        assert len(msgs2) == 1
        assert msgs2[0].body == "Treść sprawdzianu"
        assert calls == ["/wiadomosci/1/5/77777"]

        # 3. Wiadomość jest w known_messages oraz w known_messages_with_body -> nie pobiera ponownie
        calls.clear()
        msgs3 = parse_messages_html(
            html,
            known_messages=known,
            fetch_body_fn=mock_fetch,
            known_messages_with_body=known,
        )
        assert len(msgs3) == 1
        assert calls == []

    def test_parse_message_details_html(self):
        # 1. Zwykły HTML z kontenerem container-message-content
        html1 = '<html><body><div class="container-message-content">Treść wiadomości testowej</div></body></html>'
        assert parse_message_details_html(html1) == "Treść wiadomości testowej"

        # 2. Alternatywny kontener table.container-message
        html2 = '<table class="container-message"><tr><td>Nagłówek</td></tr><tr><td>Treść w tabeli</td></tr></table>'
        assert parse_message_details_html(html2) == "Treść w tabeli"

        # 3. Pusty lub brak kontenera
        assert parse_message_details_html("<html><body>Brak treści</body></html>") == ""

    def test_parse_message_details_from_view_source(self):
        # Zrzut Chrome view-source z znacznikami <td class="line-content">
        view_source_html = """
        <html><body><div class="source-container"><table><tbody>
            <tr><td class="line-number" value="1"></td><td class="line-content">&lt;div class="container-message-content"&gt;Treść z view source&lt;/div&gt;</td></tr>
        </tbody></table></div></body></html>
        """
        assert parse_message_details_html(view_source_html) == "Treść z view source"

        # Sprawdzenie na realnym pliku od użytkownika jeśli istnieje
        root_file = Path(__file__).parent.parent / "wiadomosci_1_5_3704610_f0.html"
        if root_file.exists():
            body = parse_message_details_html(root_file.read_text(encoding="utf-8"))
            assert "Szanowni Państwo" in body
            assert "obiad" in body.lower()


class TestAnnouncementsParser:
    """Testy parsowania ogłoszeń szkolnych."""

    def test_parse_announcements_fixture(self):
        fixture_html = (FIXTURES_DIR / "announcements.html").read_text(encoding="utf-8")
        announcements = parse_announcements_html(fixture_html)

        assert len(announcements) == 2
        a1 = announcements[0]
        assert a1.title == "Dni wolne od zajęć dydaktycznych"
        assert a1.sender == "Sekretariat"
        assert a1.datetime == "2026-09-05"
        assert "harmonogramie" in a1.body

        a2 = announcements[1]
        assert a2.title == "Rozpoczęcie roku szkolnego"
        assert a2.sender == "Dyrekcja Szkoły"

    def test_parse_announcements_empty_html(self):
        assert parse_announcements_html("<div>Brak ogłoszeń</div>") == []


class TestGradesParser:
    """Testy parsowania ocen ucznia."""

    def test_parse_grades_fixture(self):
        fixture_html = (FIXTURES_DIR / "grades.html").read_text(encoding="utf-8")
        grades = parse_grades_html(fixture_html)

        # 3 oceny (2 z polskiego, 1 z matematyki), ukryta ocena 999999 zignorowana
        assert len(grades) == 3
        ids = {g.id for g in grades}
        assert ids == {"1001", "1002", "1003"}
        assert "999999" not in ids

        g_polski_spr = next(g for g in grades if g.id == "1001")
        assert g_polski_spr.subject == "Język polski"
        assert g_polski_spr.grade == "5"
        assert g_polski_spr.category == "Sprawdzian"
        assert g_polski_spr.weight == "3"
        assert g_polski_spr.teacher == "Anna Nowak"
        assert g_polski_spr.comment == "Lektura"

        g_polski_kart = next(g for g in grades if g.id == "1002")
        assert g_polski_kart.grade == "4+"
        assert g_polski_kart.weight == "1"

        g_mat = next(g for g in grades if g.id == "1003")
        assert g_mat.subject == "Matematyka"
        assert g_mat.grade == "6"
        assert g_mat.category == "Praca klasowa"

    def test_parse_grades_empty_html(self):
        assert parse_grades_html("<html><body>Nie ma ocen</body></html>") == []

    def test_parse_real_grades_fixture_and_zachowanie(self):
        """Testuje parsowanie realistycznego layoutu Librus Synergia wraz z oceną z zachowania."""
        fixture_html = (FIXTURES_DIR / "real_grades_anon.html").read_text(encoding="utf-8")
        grades = parse_grades_html(fixture_html)
        subjects = parse_subjects_from_html(fixture_html)

        # Sprawdzenie wyciągnięcia 17 przedmiotów (w tym Taniec, Historia bez ocen)
        assert len(subjects) == 17
        assert "Taniec" in subjects
        assert "Zachowanie" in subjects
        assert "Historia" in subjects
        assert "Język polski" in subjects
        assert "Matematyka" in subjects

        # Sprawdzenie wyciągnięcia oceny z zachowania
        zach_grades = [g for g in grades if g.subject == "Zachowanie"]
        assert len(zach_grades) == 1
        g_zach = zach_grades[0]
        assert g_zach.id == "79640"
        assert g_zach.grade == "1"
        assert g_zach.category == "poszanowanie norm etycznych"
        assert g_zach.date == "2026-09-12"
        assert g_zach.teacher == "Maria Nauczycielka"

        # Łączna liczba ocen: 31 przedmiotowych + 1 z zachowania = 32
        assert len(grades) == 32


class TestTimetableParser:
    """Testy parsowania terminarza (sprawdziany i nieobecności nauczycieli)."""

    def test_parse_timetable_fixture(self):
        fixture_html = (FIXTURES_DIR / "timetable.html").read_text(encoding="utf-8")
        entries = parse_timetable_html(fixture_html)

        assert len(entries) == 2

        # Sprawdzian z matematyki
        test_entry = next(e for e in entries if e.id == "501")
        assert test_entry.date == "2026-10-15"
        assert test_entry.type == "test"
        assert test_entry.category == "Sprawdzian"
        assert test_entry.subject == "Matematyka"
        assert test_entry.lesson_no == "3"
        assert test_entry.teacher == "Jan Kowalski"
        assert test_entry.description == "Sprawdzian z działu 1"

        # Nieobecność nauczyciela
        absence_entry = next(e for e in entries if "801" in e.id)
        assert absence_entry.date == "2026-10-16"
        assert absence_entry.type == "absence"
        assert absence_entry.teacher == "Anna Nowak"
        assert absence_entry.time == "1-4"

    def test_parse_timetable_empty_html(self):
        assert parse_timetable_html("<div>Brak terminarza</div>") == []

    def test_parse_timetable_non_clickable_event_with_title(self):
        html = """
        <select name="miesiac"><option value="12" selected>Grudzień</option></select>
        <select name="rok"><option value="2026" selected>2026</option></select>
        <div class="kalendarz-dzien">
            <div class="kalendarz-numer-dnia">1</div>
            <table><tbody><tr>
                <td class="no-border-left no-border-right"
                    style="background-color: #abcdef;"
                    title="Nauczyciel: Gruc-Kozłowska Ewelina&lt;br /&gt;Opis: informacje na temat postępów w nauce&lt;br /&gt;Data dodania: 2026-11-27 13:53:41">
                    Wywiadówka: zebranie 2<br/>godz.:&nbsp;17:30<br />1c LO
                </td>
            </tr></tbody></table>
        </div>
        """
        entries = parse_timetable_html(html)
        assert len(entries) == 1
        ev = entries[0]
        assert ev.id.startswith("event_")
        assert ev.date == "2026-12-01"
        assert ev.type == "event"
        assert ev.category == "Wywiadówka"
        assert ev.teacher == "Gruc-Kozłowska Ewelina"
        assert ev.time == "17:30"
        assert ev.add_date == "2026-11-27 13:53:41"
        assert "Wywiadówka: zebranie 2" in ev.description
        assert "informacje na temat postępów w nauce" in ev.description


class TestScheduleParser:
    """Testy parsowania planu lekcji."""

    def test_parse_schedule_fixture(self):
        fixture_html = (FIXTURES_DIR / "schedule.html").read_text(encoding="utf-8")
        lessons = parse_schedule_html(fixture_html)

        # 3 lekcje znalezione w planie:
        # 1. Poniedziałek lekcja 1: Język polski (normalna)
        # 2. Wtorek lekcja 1: Historia (odwołana)
        # 3. Poniedziałek lekcja 2: Matematyka (zastępstwo)
        assert len(lessons) == 3

        l_normal = next(les for les in lessons if les.date == "2026-10-12" and les.lesson_no == 1)
        assert l_normal.subject == "Język polski"
        assert l_normal.classroom == "12"
        assert l_normal.teacher == "Anna Nowak"
        assert l_normal.is_cancelled is False
        assert l_normal.is_substitution is False

        l_cancelled = next(les for les in lessons if les.date == "2026-10-13" and les.lesson_no == 1)
        assert l_cancelled.subject == "Historia"
        assert l_cancelled.is_cancelled is True

        l_sub = next(les for les in lessons if les.date == "2026-10-12" and les.lesson_no == 2)
        assert l_sub.is_substitution is True
        assert "Biologia" in l_sub.substitution_info or "Zielińska" in l_sub.substitution_info

    def test_parse_schedule_empty_html(self):
        assert parse_schedule_html("<div>Brak planu</div>") == []

    def test_parse_schedule_substitution_filters_original_lesson(self):
        """Test weryfikujący, że gdy lekcja została zastąpiona inną (np. Informatyka zastąpiona Matematyką),
        oryginalna lekcja nie jest dublowana w tym samym oknie czasowym."""
        html = """
        <table class="plan-lekcji decorated">
          <thead>
            <tr><th>Nr</th><th>Godz</th><th>Poniedziałek (2026-10-12)</th></tr>
          </thead>
          <tbody>
            <tr>
              <td>1</td>
              <td>08:00 - 08:45</td>
              <td id="timetableEntryBox" data-date="2026-10-12">
                <div class="text" style="text-decoration: line-through;">
                  <b>Informatyka</b> s. 101 Jan Informatyk
                </div>
                <div class="text">
                  <a title="Zastępstwo<br>Przedmiot: Informatyka<br>Nauczyciel: Adam Nowak<br>Sala: 102">
                    <b>Matematyka</b> s. 102
                  </a>
                </div>
                <div class="plan-lekcji-info">Zastępstwo za: Informatyka</div>
              </td>
            </tr>
          </tbody>
        </table>
        """
        lessons = parse_schedule_html(html)
        assert len(lessons) == 1
        assert lessons[0].subject == "Matematyka"
        assert lessons[0].is_substitution is True
        assert lessons[0].classroom == "102"
        assert "Informatyka" in lessons[0].substitution_info

    def test_parse_schedule_free_day_in_info(self):
        """Test weryfikujący, że lekcje z 'dzień wolny szkoły' w plan-lekcji-info są oznaczane jako dzień wolny i odwołane."""
        html = """
        <table class="plan-lekcji decorated">
          <thead>
            <tr><th>Nr</th><th>Godz</th><th>Środa 2026-11-11</th></tr>
          </thead>
          <tbody>
            <tr>
              <td>1</td>
              <td>08:30 - 09:15</td>
              <td id="timetableEntryBox" data-date="2026-11-11" data-time_from="08:30" data-time_to="09:15">
                <div class="center plan-lekcji-info" style="background-color: rgb(255, 120, 120);">
                  dzień wolny szkoły
                </div>
                <div class="text">
                  <b>Zajęcia praktyczno-techniczne</b><br>- Sędek Waldemar
                </div>
              </td>
            </tr>
          </tbody>
        </table>
        """
        lessons = parse_schedule_html(html)
        assert len(lessons) == 1
        lesson = lessons[0]
        assert lesson.date == "2026-11-11"
        assert lesson.subject == "Zajęcia praktyczno-techniczne"
        assert lesson.is_cancelled is True
        assert lesson.is_free_day is True
        assert "dzień wolny" in lesson.substitution_info.lower()
        assert "dzień wolny" in lesson.info.lower()

    def test_parse_schedule_free_day_in_column_header(self):
        """Test weryfikujący, że lekcje w kolumnie z nagłówkiem 'Święto' są oznaczane jako dzień wolny."""
        html = """
        <table class="plan-lekcji decorated">
          <thead>
            <tr><th>Nr</th><th>Godz</th><th>Środa 2026-11-11 (Święto Niepodległości)</th></tr>
          </thead>
          <tbody>
            <tr>
              <td>1</td>
              <td>08:00 - 08:45</td>
              <td id="timetableEntryBox" data-date="2026-11-11" data-time_from="08:00" data-time_to="08:45">
                <div class="text">
                  <b>Język polski</b> s. 12
                </div>
              </td>
            </tr>
          </tbody>
        </table>
        """
        lessons = parse_schedule_html(html)
        assert len(lessons) == 1
        lesson = lessons[0]
        assert lesson.date == "2026-11-11"
        assert lesson.is_cancelled is True
        assert lesson.is_free_day is True
        assert "święto" in lesson.substitution_info.lower()


class TestAttendanceParser:
    """Testy parsowania frekwencji ucznia (/przegladaj_nb/uczen)."""

    def test_parse_attendance_fixture(self):
        fixture_html = (FIXTURES_DIR / "attendance.html").read_text(encoding="utf-8")
        result = parse_attendance_html(fixture_html)

        entries = result["entries"]
        periods = result["periods_summary"]

        assert len(entries) == 4
        assert len(periods) == 1

        # Sprawdzenie wpisu nieobecności usprawiedliwionej (u)
        u_entry = next(e for e in entries if e.id == "5001")
        assert u_entry.symbol == "u"
        assert u_entry.date == "2026-10-21"
        assert u_entry.lesson_no == 1
        assert u_entry.subject == "język angielski"
        assert u_entry.teacher == "Jan Kowalski"
        assert u_entry.is_justified is True
        assert u_entry.is_absence is True
        assert u_entry.is_late is False
        assert u_entry.is_exempt is False
        assert u_entry.justification_info == "e-Usprawiedliwienie"
        assert u_entry.color == "#2ECC71"

        # Sprawdzenie nieobecności nieusprawiedliwionej (nb)
        nb_entry = next(e for e in entries if e.id == "5002")
        assert nb_entry.symbol == "nb"
        assert nb_entry.date == "2026-10-21"
        assert nb_entry.lesson_no == 2
        assert nb_entry.subject == "matematyka"
        assert nb_entry.is_justified is False
        assert nb_entry.is_absence is True
        assert nb_entry.color == "#E74C3C"

        # Sprawdzenie spóźnienia (sp)
        sp_entry = next(e for e in entries if e.id == "5003")
        assert sp_entry.symbol == "sp"
        assert sp_entry.date == "2026-10-20"
        assert sp_entry.lesson_no == 3
        assert sp_entry.subject == "historia"
        assert sp_entry.topic == "Powstanie państwa polskiego."
        assert sp_entry.is_late is True
        assert sp_entry.is_absence is False

        # Sprawdzenie zwolnienia (zw)
        zw_entry = next(e for e in entries if e.id == "5004")
        assert zw_entry.symbol == "zw"
        assert zw_entry.date == "2026-10-20"
        assert zw_entry.lesson_no == 4
        assert zw_entry.subject == "wychowanie fizyczne"
        assert zw_entry.is_exempt is True
        assert zw_entry.is_absence is False

        # Sprawdzenie podsumowania okresu
        p1 = periods[0]
        assert p1.period == "Okres 1"
        assert p1.justified == 1
        assert p1.unjustified == 1
        assert p1.total_absences == 2
        assert p1.lates == 1
        assert p1.exemptions == 1

    def test_parse_attendance_empty_fixture(self):
        fixture_html = (FIXTURES_DIR / "attendance_empty.html").read_text(encoding="utf-8")
        result = parse_attendance_html(fixture_html)

        assert result["entries"] == []
        assert len(result["periods_summary"]) == 1
        p1 = result["periods_summary"][0]
        assert p1.period == "Okres 1"
        assert p1.justified == 0
        assert p1.unjustified == 0
        assert p1.total_absences == 0
        assert p1.lates == 0
        assert p1.exemptions == 0

    def test_parse_attendance_broken_html(self):
        result = parse_attendance_html("<div>Brak tabeli frekwencji</div>")
        assert result == {"entries": [], "periods_summary": []}

    def test_parse_attendance_view_source_dump(self):
        # Symulacja zrzutu źródła w tagach <td class="line-content">
        raw = """
        <html><body><table>
          <tr><td class="line-content">&lt;table class="big decorated"&gt;</td></tr>
          <tr><td class="line-content">&lt;tr&gt;&lt;td colspan="7"&gt;Okres 1&lt;/td&gt;&lt;/tr&gt;</td></tr>
          <tr><td class="line-content">&lt;tr&gt;&lt;td colspan="7"&gt;Brak nieobecności&lt;/td&gt;&lt;/tr&gt;</td></tr>
          <tr><td class="line-content">&lt;/table&gt;</td></tr>
        </table></body></html>
        """
        result = parse_attendance_html(raw)
        assert result["entries"] == []

