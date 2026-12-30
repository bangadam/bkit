"""Brief-3 defects G1-G7, each checked through the actual CLI."""

import json
import re

from parity import PAGES, U

PAGES.update({
    "g1-real": "<h1>Pasien</h1>" + "<p>kalimat biasa yang cukup panjang untuk paragraf nyata. </p>" * 12 + "<button>Simpan</button>",
    "g2-direct": "<div>PENTING: belum dibayar <p>" + "panjang " * 90 + "</p></div><button>Ok</button>",
    "g3-wrapper": "<div><span>Baris 1</span><button>Buka 1</button></div>",
    "g4-cut": "<button>" + "A" * 140 + "</button>",
    "g6-words": "<script>console.log('hai')</script><p>Words</p>",
    "g7-title": "<h1>Ready page</h1>",
})


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def success(k, *args):
    result = k.go(list(args))
    require(result["rc"] == 0, str(result))
    return result["stdout"]


def absent_real(k, rounds):
    success(k, "open", U + "/g1-real")
    result = k.go(["--json", "find", "ABSENT_FROM_REAL_PAGE"])
    require(result["rc"] == 7 and json.loads(result["stdout"])["code"] == "not_found", str(result))


def direct_prefix(k, rounds):
    success(k, "open", U + "/g2-direct")
    text = success(k, "snapshot")
    require("PENTING: belum dibayar" in text and "panjang" in text, text)


def whitespace_wrapper(k, rounds):
    success(k, "open", U + "/g3-wrapper")
    text = success(k, "snapshot")
    require('text "Baris 1"' in text and 'button "Buka 1"' in text, text)
    require("Baris 1Buka 1" not in text, "wrapper hid child text: " + text)


def cut_mark(k, rounds):
    success(k, "open", U + "/g4-cut")
    text = success(k, "snapshot")
    require(re.search(r'button "A{90,100}…"', text) is not None, "cut name has no ellipsis: " + text)


def immediate_death(k, rounds):
    from agent import fixture_engine
    fixture_engine(k)
    success(k, "open", "http://fake.test/last?token=must-not-leak")
    (k.d / "mode").write_text("engine_death")
    for _ in range(2):
        result = k.go(["--json", "status"])
        payload = json.loads(result["stdout"])
        require(result["rc"] == 3 and payload["code"] in ("engine_unavailable", "no_session"), str(result))
        if payload["code"] == "no_session":
            require("http://fake.test/last" in payload["message"] and "must-not-leak" not in payload["message"], str(payload))


def own_words(k, rounds):
    success(k, "open", U + "/g6-words")
    text = success(k, "tabs")
    require('"default"' not in text and "default (current)" in text, text)
    text = success(k, "status")
    require("tab: default" in text and 'tab: "default"' not in text, text)
    text = success(k, "console")
    require('[log] "hai"' in text and '["log"]' not in text, text)
    text = success(k, "requests")
    require('200 navigation "' in text and '"navigation"' not in text, text)


def settled_title(k, rounds):
    for _ in range(max(5, rounds)):
        text = success(k, "open", U + "/g7-title")
        require('title: "g7-title"' in text and "Ready page" in text, "open returned before title was ready: " + text)
        success(k, "close")


CASES = {
    "G1 absent on real page is not_found": absent_real,
    "G2 direct prefix survives long wrapper": direct_prefix,
    "G3 whitespace-equivalent wrapper exposes children": whitespace_wrapper,
    "G4 100-character cut carries ellipsis": cut_mark,
    "G5 immediate engine death is never connect_failed": immediate_death,
    "G6 own words unquoted page words quoted": own_words,
    "G7 open waits for page title": settled_title,
}
