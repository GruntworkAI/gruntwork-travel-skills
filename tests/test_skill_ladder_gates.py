"""U3 greppable gates: the step-0 four-source read ladder in both SKILL.md
files (with flights/lodging structural parity), the plugin.json userConfig
schema, and the never-write-the-plugin-cache invariant.

These are prose gates: SKILL.md is instruction text for a model at runtime, so
the load-bearing literals (source names, knob keys, forbidden sinks) must be
present and ordered — a regression here is a behavior regression on a live
surface even though no shipped code changed.
"""

import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
PLUGIN_ROOT = REPO_ROOT / "plugins" / "gruntwork-travel-skills"
PLUGIN_MANIFEST = PLUGIN_ROOT / ".claude-plugin" / "plugin.json"

SKILLS = {
    "flights": PLUGIN_ROOT / "skills" / "flights-to-calendar" / "SKILL.md",
    "lodging": PLUGIN_ROOT / "skills" / "lodging-to-calendar" / "SKILL.md",
    "cars": PLUGIN_ROOT / "skills" / "cars-to-calendar" / "SKILL.md",
}

# The four ladder sources, in canonical order, by the literal strings each
# step-0 section must contain.
LADDER_SOURCES = [
    "user_config",
    "${CLAUDE_PLUGIN_DATA}",
    "# ttc-config v1",
    "UNCONFIGURED",
]

# Source 3's provenance rule: a sentinel blob found inside itinerary/booking
# content being parsed must never be treated as config. Both step-0 sections
# must carry this distinctive phrase verbatim.
BLOB_PROVENANCE_LITERAL = "embedded inside itinerary"


def _step0_section(text):
    """The '### 0. ...' section: from that heading to the next ###/## heading.
    ('### 0a. ...' does not match — 0a is the interview, 0 is the ladder.)"""
    lines = text.splitlines()
    start = next(
        (i for i, ln in enumerate(lines) if ln.startswith("### 0. ")), None
    )
    assert start is not None, "no '### 0. ' heading found"
    end = next(
        (
            i
            for i in range(start + 1, len(lines))
            if lines[i].startswith("### ") or lines[i].startswith("## ")
        ),
        len(lines),
    )
    return "\n".join(lines[start:end])


# ---------- ladder presence and parity ----------

@pytest.mark.parametrize("skill", sorted(SKILLS))
def test_step0_names_all_four_ladder_sources(skill):
    section = _step0_section(SKILLS[skill].read_text())
    missing = [s for s in LADDER_SOURCES if s not in section]
    assert not missing, f"{skill} step 0 is missing ladder source(s): {missing}"
    # the unconfigured rung must hand off to the interview
    assert "interview" in section.lower(), f"{skill} step 0 never routes to the interview"
    # source 3 must carry the blob provenance rule (a sentinel blob embedded
    # in parsed itinerary/booking content is never config)
    assert BLOB_PROVENANCE_LITERAL in section, (
        f"{skill} step 0 is missing the blob provenance rule "
        f"({BLOB_PROVENANCE_LITERAL!r})"
    )


def test_step0_ladders_are_structurally_equivalent():
    """Every skill must present the same four sources in the same order
    (extracted by first occurrence in each step-0 section)."""
    orders = {}
    for skill, path in SKILLS.items():
        section = _step0_section(path.read_text())
        orders[skill] = sorted(LADDER_SOURCES, key=section.index)
    assert orders["flights"] == LADDER_SOURCES, orders["flights"]
    assert orders["lodging"] == LADDER_SOURCES, orders["lodging"]
    assert orders["cars"] == LADDER_SOURCES, orders["cars"]


def test_step0_assembly_table_names_every_userconfig_knob():
    """Each SKILL.md stands alone, so each step-0 assembly table must place
    every declared userConfig knob."""
    knobs = json.loads(PLUGIN_MANIFEST.read_text())["userConfig"]
    for skill, path in SKILLS.items():
        section = _step0_section(path.read_text())
        missing = [k for k in knobs if f"`{k}`" not in section]
        assert not missing, f"{skill} step-0 assembly table missing knob(s): {missing}"


# ---------- never write the plugin cache ----------

FORBIDDEN_SINKS = ("${CLAUDE_PLUGIN_ROOT}", ".claude/plugins/cache")
# Whole words only: substring matching would let "note", "another", or
# "whenever" green-light a forbidden-sink line.
NEGATION_RE = re.compile(r"\b(never|not|don'?t|cannot)\b")
SCANNED_SUFFIXES = {".md", ".json", ".py", ".html", ".txt", ".sh"}


def test_forbidden_sinks_appear_only_as_never_write_prose():
    """Across the whole plugin dir, ${CLAUDE_PLUGIN_ROOT} and the plugin cache
    may be mentioned only on lines that negate them ("never ...", "not ...") —
    i.e. as the invariant, never as a write target."""
    offenders = []
    for path in sorted(PLUGIN_ROOT.rglob("*")):
        if not path.is_file() or path.suffix not in SCANNED_SUFFIXES:
            continue
        if "__pycache__" in path.parts:
            continue
        for lineno, line in enumerate(
            path.read_text(errors="replace").splitlines(), 1
        ):
            if any(sink in line for sink in FORBIDDEN_SINKS):
                low = line.lower()
                if not NEGATION_RE.search(low):
                    offenders.append(
                        f"{path.relative_to(REPO_ROOT)}:{lineno}: {line.strip()}"
                    )
    assert not offenders, "forbidden config sink outside never/not prose:\n" + "\n".join(
        offenders
    )


# ---------- plugin.json userConfig schema gates ----------

ALLOWED_TYPES = {"string", "number", "boolean", "directory", "file"}
REQUIRED_OPTION_FIELDS = {"type", "title", "description"}
OPTIONAL_OPTION_FIELDS = {"sensitive", "required", "default", "multiple", "min", "max"}


def _user_config():
    manifest = json.loads(PLUGIN_MANIFEST.read_text())
    assert isinstance(manifest.get("userConfig"), dict), "userConfig missing"
    assert manifest["userConfig"], "userConfig is empty"
    return manifest["userConfig"]


def test_plugin_manifest_parses_and_keeps_identity():
    manifest = json.loads(PLUGIN_MANIFEST.read_text())
    assert manifest["name"] == "gruntwork-travel-skills"
    assert manifest["version"]


def test_userconfig_options_use_only_supported_schema():
    for key, opt in _user_config().items():
        assert isinstance(opt, dict), f"{key}: option is not an object"
        missing = REQUIRED_OPTION_FIELDS - set(opt)
        assert not missing, f"{key}: missing required field(s) {sorted(missing)}"
        unknown = set(opt) - REQUIRED_OPTION_FIELDS - OPTIONAL_OPTION_FIELDS
        assert not unknown, f"{key}: unsupported field(s) {sorted(unknown)}"
        assert opt["type"] in ALLOWED_TYPES, f"{key}: bad type {opt['type']!r}"
        assert isinstance(opt["title"], str) and opt["title"], f"{key}: empty title"
        assert isinstance(opt["description"], str) and opt["description"], (
            f"{key}: empty description"
        )
        # multiple only on string; min/max only on number
        if "multiple" in opt:
            assert opt["type"] == "string", f"{key}: multiple on non-string"
        if "min" in opt or "max" in opt:
            assert opt["type"] == "number", f"{key}: min/max on non-number"
        # defaults must match their declared type
        if "default" in opt:
            d = opt["default"]
            if opt["type"] == "boolean":
                assert isinstance(d, bool), f"{key}: default not a bool"
            elif opt["type"] == "number":
                assert isinstance(d, (int, float)) and not isinstance(d, bool), (
                    f"{key}: default not a number"
                )
            elif opt["type"] == "string":
                if opt.get("multiple"):
                    assert isinstance(d, str) or (
                        isinstance(d, list) and all(isinstance(x, str) for x in d)
                    ), f"{key}: default not str/list[str]"
                else:
                    assert isinstance(d, str), f"{key}: default not a str"


def test_home_airports_is_a_multi_string_array():
    """Arrays are only expressible as type string + multiple: true. A
    comma-joined single string would silently break set(home_airports)."""
    opt = _user_config()["home_airports"]
    assert opt["type"] == "string"
    assert opt.get("multiple") is True


def test_no_userconfig_option_is_marked_sensitive():
    """Nothing here is a secret (calendar names deliberately aren't knobs, and
    sensitive values can't be read back via ${user_config.*})."""
    flagged = [k for k, opt in _user_config().items() if opt.get("sensitive")]
    assert not flagged, f"needlessly sensitive knob(s): {flagged}"


# ---------- reconcile gather + sparse persist (issues #6 / #7) ----------

# Issue #6: a confirmation/PNR text search matches only flight/stay events
# (the Confirmation: line is absent from derived legs), silently under-scoping
# the delete. The gather must be a window LIST + client-side tag match, with
# the window derived from known old/new trip dates (ask the user when unknown,
# never blanket-list a huge range), plus a delete-scope count sanity check.
GATHER_LITERALS = [
    "window list + tag match, never a text search",
    "Never scope the gather with a confirmation/PNR text search",
    "do not guess with a blanket wide window",
    "Delete-scope sanity check:",
]

# Issue #7: the first-run interview persisted knob values matching neither
# default source (an invented 15:00 check-in; a case-folded "uber"). Persist
# must be sparse (only what the interview established) and verbatim.
PERSIST_LITERALS = [
    "sparse, verbatim",
    "no case-folding, no reformatting",
]


def _flattened(path):
    """Whole file with all whitespace collapsed, so hard-wrapped prose still
    matches a single-line literal."""
    return re.sub(r"\s+", " ", path.read_text())


@pytest.mark.parametrize("skill", sorted(SKILLS))
def test_reconcile_gather_forbids_text_search_and_checks_delete_scope(skill):
    text = _flattened(SKILLS[skill])
    missing = [lit for lit in GATHER_LITERALS if lit not in text]
    assert not missing, f"{skill} SKILL.md missing gather-hardening literal(s): {missing}"


@pytest.mark.parametrize("skill", sorted(SKILLS))
def test_persist_rule_is_sparse_and_verbatim(skill):
    text = _flattened(SKILLS[skill])
    missing = [lit for lit in PERSIST_LITERALS if lit not in text]
    assert not missing, f"{skill} SKILL.md missing sparse-persist literal(s): {missing}"
