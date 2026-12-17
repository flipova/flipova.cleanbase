from effaceur.core import catalog, gdpr, imapconn, mailparse, templates
from effaceur.core.vault import Vault


def test_uid_set():
    assert imapconn.uid_set([1, 2, 3, 7, 9, 10]) == "1:3,7,9:10"
    assert imapconn.uid_set([5]) == "5"
    batches = list(imapconn.chunked_uid_sets(list(range(1, 2500)), max_count=1000))
    assert [len(b) for b in batches] == [1000, 1000, 499]


def test_parse_list_special_use():
    f = imapconn.parse_list_line(rb'(\HasNoChildren \Trash) "/" "[Gmail]/Corbeille"')
    assert f.name == "[Gmail]/Corbeille" and f.special == "trash"
    f = imapconn.parse_list_line(rb'(\HasNoChildren) "." INBOX.&AMk-l&AOk-ments envoy&AOk-s')
    assert f.display == "INBOX.Éléments envoyés"
    f = imapconn.parse_list_line(rb'(\Noselect \HasChildren) "/" "[Gmail]"')
    assert not f.selectable


def test_guess_special_by_name():
    fs = [imapconn.parse_list_line(x) for x in
          (rb'() "/" INBOX', rb'() "/" Corbeille', rb'() "/" "Courrier ind&AOk-sirable"', rb'() "/" Envoy&AOk-s')]
    imapconn._guess_special(fs)
    assert [f.special for f in fs] == ["inbox", "trash", "junk", "sent"]


def test_utf7_roundtrip():
    for name in ["Éléments envoyés", "Boîte & co", "日本語", "plain"]:
        assert mailparse.imap_utf7_decode(mailparse.imap_utf7_encode(name)) == name


def test_list_unsubscribe():
    v = "<mailto:unsub@news.example.com?subject=stop>, <https://example.com/u?id=1>"
    assert mailparse.parse_list_unsubscribe(v) == ["mailto:unsub@news.example.com?subject=stop",
                                                   "https://example.com/u?id=1"]
    assert mailparse.is_one_click("List-Unsubscribe=One-Click")
    assert not mailparse.is_one_click(None)


def test_root_domain():
    assert mailparse.root_domain("mail.news.exemple.fr") == "exemple.fr"
    assert mailparse.root_domain("shop.example.co.uk") == "example.co.uk"


def test_vault(tmp_path):
    v = Vault(str(tmp_path / "v.json"))
    v.create("12345678")
    v.set("k", {"a": 1})
    v2 = Vault(str(tmp_path / "v.json"))
    assert not v2.unlock("mauvais!")
    assert v2.unlock("12345678") and v2.get("k") == {"a": 1}
    assert b"12345678" not in (tmp_path / "v.json").read_bytes()


def test_catalog_and_templates():
    assert len(catalog.brokers()) > 700
    assert catalog.broker("sirdata")["email"] == "dpo@sirdata.fr"
    fr = catalog.filter_brokers("FR")
    assert fr[0]["region"] == "eu"
    assert not any(b.get("countries") == ["DE"] for b in fr)
    subj, body = templates.render("erasure", "fr", {"full_name": "Marie Dupont", "email": "m@x.fr",
                                                    "city": "Lyon", "postal_code": "69001"}, "ACME")
    assert "article 21" in body and "Marie Dupont" in body and "69001 Lyon" in body


def test_classify():
    assert gdpr.classify("We could not find any records matching your details") == "no_data"
    assert gdpr.classify("Vos données ont été supprimées. La suppression effectuée.") == "done"
    assert gdpr.classify("Please click the link below to confirm your request") == "confirm_needed"
    assert gdpr.classify("Merci de joindre une pièce d'identité") == "info_needed"
    assert gdpr.classify("Merci pour votre message") == "replied"


def test_fetch_parsing_uid_after_literal():
    class FakeImap:
        def uid(self, *a):
            return "OK", [(b'1 (BODY[HEADER.FIELDS (FROM SUBJECT)] {40}', b"From: a@b.fr\r\nSubject: Salut\r\n\r\n"),
                          b' UID 42 RFC822.SIZE 900 FLAGS (\\Seen))']
    c = imapconn.ImapConnection("x")
    c.conn = FakeImap()
    recs = list(c.fetch_headers([42]))
    assert recs[0]["uid"] == 42 and recs[0]["size"] == 900 and recs[0]["subject"] == "Salut"
    assert "\\Seen" in recs[0]["flags"]
