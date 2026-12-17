#!/usr/bin/env python3
"""texcount.py -- Python port of texcount.pl (TeXcount 3.2).

Counts words in TeX and LaTeX files, ignoring macros, tables, formulae, etc.
This is a directish port of the original Perl script by Einar Andreas
Rodland (published under the LaTeX Project Public License and is released under
the same license).

Ported by Joe Marshall 2026


Usage: python texcount.py [options] files
Use -help (or -h) for help.
"""

import argparse
import os
import re
import sys
import textwrap
import unicodedata

from pathlib import Path

##### Version information
VERSIONNUMBER = "3.2"
VERSIONDATE = "2020 Aug 04"

##### Terminal width
def _terminal_width():
    try:
        width = os.get_terminal_size().columns
    except (OSError, ValueError):
        width = None
    if width is None:
        width = 76
    if width < 60:
        width = 60
    if width > 120:
        width = 120
    return width

TERMINALWIDTH = _terminal_width()


###### Named constants
INCLUDE_NONE, INCLUDE_AFTER, INCLUDE_MERGE = 0, 1, 2
HTML_NONE, HTML_CORE, HTML_FULL = 0, 1, 2


###### Global settings and variables
class G:
    """Global options and settings (mirrors the Perl script's globals)."""
    htmlstyle = HTML_NONE
    texcodeoutput = 0
    encoding = None
    encoding_guess_order = ["ascii", "utf8", "latin1"]
    output_encoding = None
    alphabet_scripts = ["Digit", "Is_alphabetic"]
    logogram_scripts = ["Ideographic", "Katakana", "Hiragana", "Thai", "Lao", "Hangul"]

    includeTeX = INCLUDE_NONE
    include_bibliography = 0
    substitutions = {}
    included_packages = set()
    default_package_option = "default"

    sumweights = []
    option_word_freq = 0
    option_word_class_freq = 0
    option_macro_stat = 0

    strictness = 0
    default_verbosity = 0
    default_printlevel = 0
    printlevel = None
    showstates = 0
    showcodes = -1
    showsubcounts = 0
    separatorstyleregex = "^word"
    separator = ""

    show_version = 0
    totalflag = 0
    briefsum = 0
    outputtemplate = None
    final_line_break = 1

    option_fast = 1

    blankline = 0
    errorcount = 0
    warnings = {}
    word_freq = {}
    macro_usage = {}

    htmlfile = None
    cssfile = None
    csshref = None
    htmlhead = []
    htmlopen = None
    htmlclose = None

    # CMD specific
    startup_options = []
    filelist = []
    globalworkdir = "./"
    workdir = None
    auxdir = None
    file_from_stdin = 0

    # Letter/word patterns (built in apply_language_options)
    letter_pattern = None
    word_patterns = None
    word_pattern = None
    macro_option_pattern = None

    # Rule hashes (built in _build_rules)
    texmacro = {}
    texmacrocount = {}
    texenvir = {}
    texfileinclude = {}
    texpreamble = {}
    texfloatinc = {}
    texpackageinc = {}
    package_texmacro = {}
    package_texmacrocount = {}
    package_texenvir = {}
    package_texfileinclude = {}
    package_texpreamble = {}
    package_texfloatinc = {}
    package_texpackageinc = {}
    package_subpackage = {}
    default_packages = {}
    breakpoints_options = {}
    breakpoints = {}

    # Verbosity styles
    styles = {}
    style = {}

    # Word type rules
    wordtype = {}
    wordtype2state = {}

    # Counting state
    size_cnt = 8
    countkey = []
    countdesc = []
    key2cnt = {}
    key2state = {}
    state2key = {}
    state2cnt = {}
    state2style = {}
    state_first_priority = []
    state_mid_priority = []
    state_last_priority = []
    transition2state = {}

    main = None


###### Parsing states
STATE_IGNORE = -1
STATE_MATH = -2
STATE_FLOAT = -10
STATE_EXCLUDE_STRONG = -20
STATE_EXCLUDE_STRONGER = -30
STATE_EXCLUDE_ALL = -40
STATE_SPECIAL_ARGUMENT = -90
STATE_PREAMBLE = -99
STATE_TEXT = 1
STATE_TEXT_HEADER = 2
STATE_TEXT_FLOAT = 3
STATE_TO_HEADER = 4
STATE_TO_FLOAT = 5
STATE_TO_INLINEMATH = 6
STATE_TO_DISPLAYMATH = 7
__STATE_EXCLUDE_ = -10
__STATE_NULL = 1
_STATE_OPTION = -1000
_STATE_NOOPTION = -1001
_STATE_AUTOOPTION = -1002

PREFIX_PARAM_OPTION = " "
PREFIX_ENVIR = "begin"

# Counter indices
SIZE_CNT_DEFAULT = 8
CNT_FILE = 0
CNT_WORDS_TEXT = 1
CNT_WORDS_HEADER = 2
CNT_WORDS_OTHER = 3
CNT_COUNT_HEADER = 4
CNT_COUNT_FLOAT = 5
CNT_COUNT_INLINEMATH = 6
CNT_COUNT_DISPLAYMATH = 7

# Token types
TOKEN_SPACE = -1
TOKEN_COMMENT = 0
TOKEN_WORD = 1
TOKEN_SYMBOL = 2
TOKEN_MACRO = 3
TOKEN_BRACE = 4
TOKEN_BRACKET = 5
TOKEN_MATH = 6
TOKEN_LINEBREAK = 9
TOKEN_TC = 666
TOKEN_END = 999

# Special strings
_PARAM_ = "<param>"
STRING_PARAMETER = "{_}"
STRING_OPTIONAL_PARAM = "[_]"
STRING_GOBBLED_OPTION = "[]"
STRING_ERROR = "<error>"
_REGEX_NUMBER = re.compile(r"^\d+$")
_STDIN_ = "<STDIN>"


###### State helper methods
def state_is_text(st):
    return st >= STATE_TEXT


def state_is_parsed(st):
    return st >= STATE_TEXT or st == STATE_PREAMBLE


def state_text_cnt(st):
    return G.state2cnt.get(st)


def state_is_exclude(st):
    return st <= __STATE_EXCLUDE_


def state_inc_envir(st):
    return st > STATE_EXCLUDE_STRONG


def state_to_text(st):
    name = G.state2key.get(st)
    if name is not None:
        st = name
    return st


def state_to_style(st):
    return G.state2style.get(st)


def add_new_counter(key, desc, like=None):
    state = G.size_cnt
    cnt = G.size_cnt
    key = key.lower()
    if like is None:
        like = CNT_WORDS_OTHER
    G.key2cnt[key] = cnt
    G.countkey.append(key)
    G.countdesc.append(desc)
    if like < len(G.sumweights):
        G.sumweights[cnt] = G.sumweights[like]
    G.key2state[key] = state
    G.state2key[state] = key
    G.state2cnt[state] = cnt
    G.state2style[state] = "altwd"
    G.state_mid_priority.append(state)
    G.size_cnt += 1


###### Unicode property support (subset of Perl's \p{...})
def _ucd_ranges():
    """Return {property_name: [(lo, hi), ...]} from the unicodedata module."""
    import unicodedata as ud
    ranges = {}
    for cp in range(0x110000):
        ch = chr(cp)
        cat = ud.category(ch)
        props = set()
        if ud.bidirectional(ch) in ("L", "R", "AL"):
            props.add("Alphabetic")
        if cat in ("Nd", "Nl", "No"):
            props.add("Digit")
        if cat.startswith("L"):
            props.add("Alphabetic")
        if cat in ("Nd",):
            props.add("Decimal_Digit_Value")
        if cat in ("P", "S") and cp not in (0x24, 0x25, 0x5C) and not (0x7B <= cp <= 0x7E):
            props.add("Punctuation")
        if cat == "Zs" and cp == 0x20:
            pass
        # Scripts
        script = ud.unidata_version and None
        try:
            script = ud.name(ch)
        except ValueError:
            script = None
        # Determine script via character name heuristics is unreliable; use
        # explicit ranges below instead.
        ranges.setdefault(cat, []).append(cp)
    return ranges


# Explicit script ranges (sufficient for the scripts TeXcount uses)
_SCRIPT_RANGES = {
    "Han": [(0x4E00, 0x9FFF), (0x3400, 0x4DBF), (0x20000, 0x2A6DF),
            (0x2A700, 0x2B73F), (0x2B740, 0x2B81F), (0xF900, 0xFAFF)],
    "Katakana": [(0x30A0, 0x30FF), (0x31F0, 0x31FF), (0xFF66, 0xFF9F)],
    "Hiragana": [(0x3040, 0x309F)],
    "Hangul": [(0x1100, 0x11FF), (0x3130, 0x318F), (0xAC00, 0xD7AF),
               (0xA960, 0xA97F), (0xD7B0, 0xD7FF)],
    "Thai": [(0x0E00, 0x0E7F)],
    "Lao": [(0x0E80, 0x0EFF)],
    "Latin": [(0x0041, 0x005A), (0x0061, 0x007A), (0x00C0, 0x024F),
              (0x1E00, 0x1EFF)],
}


def _in_ranges(cp, ranges):
    lo, hi = 0, len(ranges) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        a, b = ranges[mid]
        if cp < a:
            hi = mid - 1
        elif cp > b:
            lo = mid + 1
        else:
            return True
    return False


def _script_of(ch):
    cp = ord(ch)
    for name, ranges in _SCRIPT_RANGES.items():
        if _in_ranges(cp, ranges):
            return name
    return None


def _is_alphabetic(ch):
    if _script_of(ch) in ("Han", "Katakana", "Hiragana", "Thai", "Lao", "Hangul"):
        return False
    cat = unicodedata.category(ch)
    if cat.startswith("L"):
        return True
    return unicodedata.bidirectional(ch) in ("L", "R", "AL")


def _is_digit(ch):
    return unicodedata.category(ch) == "Nd"


def _is_punctuation(ch):
    cp = ord(ch)
    if cp in (0x24, 0x25, 0x5C) or 0x7B <= cp <= 0x7E:
        return False
    cat = unicodedata.category(ch)
    return cat.startswith("P") or cat == "S"


def _property_match(prop, ch):
    """Evaluate a Perl-style Unicode property name against a character."""
    if prop == "Digit":
        return _is_digit(ch)
    if prop == "Is_alphabetic":
        return _is_alphabetic(ch)
    if prop == "Is_alphanumeric":
        return _is_alphabetic(ch) or _is_digit(ch)
    if prop == "Is_punctuation":
        return _is_punctuation(ch)
    if prop == "Is_cjk":
        return _script_of(ch) in ("Han", "Katakana", "Hiragana", "Hangul")
    if prop == "Is_cjkpunctuation":
        cp = ord(ch)
        return ((0x3000 <= cp <= 0x303F) or (0x2018 <= cp <= 0x201F)
                or (0xFF01 <= cp <= 0xFF0F) or (0xFF1A <= cp <= 0xFF1F)
                or (0xFF3B <= cp <= 0xFF3F))
    if prop in _SCRIPT_RANGES:
        return _script_of(ch) == prop
    return False


def _is_property_valid(prop):
    if not re.match(r"^\w+$", prop):
        return False
    return prop in ("Digit", "Is_alphabetic", "Is_alphanumeric",
                    "Is_punctuation", "Is_cjk", "Is_cjkpunctuation") \
        or prop in _SCRIPT_RANGES


###### Build global definitions (states, counters, styles, rules)
def _build_globals():
    G.countkey[:] = ["file", "word", "hword", "oword", "header", "float",
                     "inmath", "dsmath"]
    G.countdesc[:] = ["Files", "Words in text", "Words in headers",
                      "Words outside text (captions, etc.)", "Number of headers",
                      "Number of floats/tables/figures",
                      "Number of math inlines", "Number of math displayed"]

    def add_keys_to_hash(hash_, value, *keys):
        for k in keys:
            hash_[k] = value

    add_keys_to_hash(G.key2cnt, CNT_FILE, "file")
    add_keys_to_hash(G.key2cnt, CNT_WORDS_TEXT, "text", "word", "w", "wd")
    add_keys_to_hash(G.key2cnt, CNT_WORDS_HEADER, "headerword", "hword", "hw", "hwd")
    add_keys_to_hash(G.key2cnt, CNT_WORDS_OTHER, "otherword", "other", "oword", "ow", "owd")
    add_keys_to_hash(G.key2cnt, CNT_COUNT_HEADER, "header", "heading", "head")
    add_keys_to_hash(G.key2cnt, CNT_COUNT_FLOAT, "float", "table", "figure")
    add_keys_to_hash(G.key2cnt, CNT_COUNT_INLINEMATH, "inline", "inlinemath", "imath", "eq")
    add_keys_to_hash(G.key2cnt, CNT_COUNT_DISPLAYMATH, "displaymath", "dsmath", "dmath", "ds")

    add_keys_to_hash(G.key2state, STATE_TEXT, "text", "word", "w", "wd")
    add_keys_to_hash(G.key2state, STATE_TEXT_HEADER, "headertext", "headerword", "hword", "hw", "hwd")
    add_keys_to_hash(G.key2state, STATE_TEXT_FLOAT, "otherword", "other", "oword", "ow", "owd")
    add_keys_to_hash(G.key2state, STATE_TO_HEADER, "header", "heading", "head")
    add_keys_to_hash(G.key2state, STATE_TO_FLOAT, "float", "table", "figure")
    add_keys_to_hash(G.key2state, STATE_TO_INLINEMATH, "inline", "inlinemath", "imath", "eq")
    add_keys_to_hash(G.key2state, STATE_TO_DISPLAYMATH, "displaymath", "dsmath", "dmath", "ds")
    add_keys_to_hash(G.key2state, STATE_IGNORE, "ignore", "x")
    add_keys_to_hash(G.key2state, STATE_MATH, "ismath")
    add_keys_to_hash(G.key2state, STATE_FLOAT, "isfloat")
    add_keys_to_hash(G.key2state, STATE_EXCLUDE_STRONG, "xx")
    add_keys_to_hash(G.key2state, STATE_EXCLUDE_STRONGER, "xxx")
    add_keys_to_hash(G.key2state, STATE_EXCLUDE_ALL, "xall")
    add_keys_to_hash(G.key2state, STATE_SPECIAL_ARGUMENT, "specarg", "spescialarg", "specialargument")
    add_keys_to_hash(G.key2state, _STATE_OPTION, "[", " option", " opt", " optional")
    add_keys_to_hash(G.key2state, _STATE_NOOPTION, "nooption", "nooptions", "noopt", "noopts")
    add_keys_to_hash(G.key2state, _STATE_AUTOOPTION, "autooption", "autooptions", "autoopt", "autoopts")

    G.state_first_priority[:] = [
        STATE_EXCLUDE_ALL, STATE_EXCLUDE_STRONGER, STATE_EXCLUDE_STRONG,
        STATE_SPECIAL_ARGUMENT, STATE_FLOAT, STATE_MATH, STATE_IGNORE,
        STATE_PREAMBLE, STATE_TO_FLOAT, STATE_TO_HEADER,
        STATE_TO_INLINEMATH, STATE_TO_DISPLAYMATH]
    G.state_mid_priority[:] = []
    G.state_last_priority[:] = [STATE_TEXT_FLOAT, STATE_TEXT_HEADER, STATE_TEXT]

    G.state2cnt = {
        STATE_TEXT: CNT_WORDS_TEXT,
        STATE_TEXT_HEADER: CNT_WORDS_HEADER,
        STATE_TEXT_FLOAT: CNT_WORDS_OTHER}

    G.wordtype = {
        "number": re.compile(r"^-?[\d\,\.]+$"),
        "mixed": re.compile(r"(\d[^\d]|[^\d]\d)"),
        "nonum": re.compile(r"^[^\d]*$")}
    G.wordtype2state = {}

    G.transition2state = {
        STATE_TO_HEADER: [STATE_TEXT_HEADER, CNT_COUNT_HEADER],
        STATE_TO_INLINEMATH: [STATE_MATH, CNT_COUNT_INLINEMATH],
        STATE_TO_DISPLAYMATH: [STATE_MATH, CNT_COUNT_DISPLAYMATH],
        STATE_TO_FLOAT: [STATE_FLOAT, CNT_COUNT_FLOAT]}

    G.state2key = {STATE_PREAMBLE: "pre"}
    for key in ("x", "xx", "xxx", "xall", "w", "hw", "ow", "eq", "ds",
                "head", "float", "isfloat", "ismath", "specarg"):
        st = G.key2state.get(key)
        if st is not None:
            G.state2key[st] = key

    G.state2style = {
        STATE_TEXT: "word",
        STATE_TEXT_HEADER: "hword",
        STATE_TEXT_FLOAT: "oword"}

    # Break points
    bo = G.breakpoints_options
    bo["none"] = {}
    bo["part"] = {"\\part": "Part"}
    bo["chapter"] = dict(bo["part"], **{"\\chapter": "Chapter"})
    bo["section"] = dict(bo["chapter"], **{"\\section": "Section"})
    bo["subsection"] = dict(bo["section"], **{"\\subsection": "Subsection"})
    bo["default"] = bo["subsection"]
    G.breakpoints = dict(bo["none"])

    # Print styles
    st = G.styles
    st["Errors"] = {"error": "bold red", "note": "bold white"}
    st["Words"] = {"word": "blue", "hword": "bold blue", "oword": "blue", "altwd": "magenta"}
    st["Macros"] = {"cmd": "green", "fileinc": "bold green", "special": "bold red", "specarg": "red"}
    st["Options"] = {"option": "yellow", "optparm": "green"}
    st["Ignored"] = {"ignore": "cyan", "math": "magenta"}
    st["Excluded"] = {"exclcmd": "yellow", "exclenv": "yellow", "exclmath": "yellow", "mathcmd": "yellow"}
    st["Groups"] = {"document": "bold red", "envir": "red", "mathgroup": "magenta"}
    st["Comments"] = {"tc": "bold yellow", "comment": "yellow"}
    st["Sums"] = {"cumsum": "yellow"}
    st["States"] = {"state": "cyan underline"}
    core = dict(st["Errors"], **{"<printlevel>": 1})
    st["<core>"] = core
    st[0] = dict(st["Errors"], **{"<printlevel>": 0})
    st[1] = dict(core, **st["Words"], **st["Groups"], **st["Sums"])
    st[2] = dict(st[1], **st["Macros"], **st["Ignored"], **st["Excluded"])
    st[3] = dict(st[2], **st["Options"], **st["Comments"], **{"<printlevel>": 2})
    st[4] = dict(st[3], **st["States"])
    st["All"] = st[4]
    G.style = dict(st[G.default_verbosity])

    # Letter macros and patterns
    letter_macros = ("ae AE o O aa AA oe OE ss "
                     "alpha beta gamma delta epsilon zeta eta theta iota kappa lamda "
                     "mu nu xi pi rho sigma tau upsilon phi chi psi omega "
                     "Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega").split()
    specialchars = "\\\\(" + "|".join(letter_macros) + r")(\{\}|\s+|\b)"
    modifiedchars = r"\\['\"\`~^=](@|\{@\})"
    named_letter = {}
    named_letter["restricted"] = "@"
    named_letter["default"] = "(" + "|".join(["@", modifiedchars, specialchars, r"[\.\,]\d"]) + ")"
    named_letter["relaxed"] = named_letter["default"]
    G.named_letter = named_letter
    G.letter_pattern = named_letter["default"]

    named_word = {}
    named_word["letters"] = "@"
    named_word["words"] = r"(@+|@+\{@+\}|\{@+\}@+)([\-\'\.\u200c]?(@+|\{@+\}))*"
    G.word_patterns = [named_word["words"]]

    named_macro_option = {}
    named_macro_option["default"] = r"\[[^\[\]\n]*\]"
    named_macro_option["relaxed"] = r"\[\n?([^\[\]\n]\n?)*\]"
    named_macro_option["restricted"] = r"\[(\w|[,\-\s\~\.\:\;\+\?\*\_\=])*\]"
    G.macro_option_pattern = named_macro_option["default"]

    named_enc = {}
    named_enc["chinese"] = ["utf8", "gb2312", "big5"]
    named_enc["japanese"] = ["utf8", "euc-jp", "iso-2022-jp", "jis", "shiftjis"]
    named_enc["korean"] = ["utf8", "euc-kr", "iso-2022-kr"]
    G.named_encoding_guess_order = named_enc

    _build_rules()


###### Define core rules
def _build_rules():
    def add_keys_to_hash(hash_, value, *keys):
        for k in keys:
            hash_[k] = value

    texpackageinc = {}
    add_keys_to_hash(texpackageinc, ["[", "ignore", "specialargument"],
                     "\\usepackage", "\\RequirePackage")

    texpreamble = {}
    add_keys_to_hash(texpreamble, ["header"], "\\title")
    add_keys_to_hash(texpreamble, ["other"], "\\thanks")
    add_keys_to_hash(texpreamble, ["xxx", "xxx"], "\\newcommand", "\\renewcommand")
    add_keys_to_hash(texpreamble, ["xxx", "xxx", "xxx"], "\\newenvironment", "\\renewenvironment")

    texfloatinc = {"\\caption": ["[", "ignore", "otherword"]}

    texmacro = dict(texpreamble)
    texmacro.update(texfloatinc)
    texmacro.update(texpackageinc)
    add_keys_to_hash(texmacro, ["text"],
        "\\textnormal", "\\textrm", "\\textit", "\\textbf", "\\textsf", "\\texttt",
        "\\textsc", "\\textsl", "\\textup", "\\textmd", "\\makebox", "\\mbox",
        "\\framebox", "\\fbox", "\\uppercase", "\\lowercase", "\\textsuperscript",
        "\\textsubscript", "\\citetext")
    add_keys_to_hash(texmacro, ["[", "text"], "\\item")
    add_keys_to_hash(texmacro, ["[", "ignore"],
        "\\linebreak", "\\nolinebreak", "\\pagebreak", "\\nopagebreak")
    add_keys_to_hash(texmacro, ["nooption"],
        "\\left", "\\right", "\\parallel", "\\dashv", "\\in", "\\smile", "\\models",
        "\\perp", "\\mid", "\\big", "\\Big", "\\bigg", "\\Bigg", "\\lceil", "\\rceil",
        "\\lfloor", "\\rfloor", "\\N", "\\Z", "\\Q", "\\R", "\\C", "\\O", "\\emptyset",
        "\\varnothing", "\\subset", "\\supset", "\\subseteq", "\\supseteq", "\\sqsubset",
        "\\sqsupset", "\\sqsubseteq", "\\sqsupseteq", "\\pm", "\\diamond", "\\oplus",
        "\\mp", "\\bigtriangleup", "\\ominus", "\\times", "\\uplus", "\\bigtriangledown",
        "\\otimes", "\\div", "\\sqcap", "\\triangleleft", "\\oslash", "\\ast", "\\sqcup",
        "\\triangleright", "\\odot", "\\star", "\\vee", "\\bigcirc", "\\circ", "\\dagger",
        "\\wedge", "\\bullet", "\\setminus", "\\ddagger", "\\cdot", "\\wr", "\\amalg",
        "\\exists", "\\nexists", "\\forall", "\\neg", "\\lor", "\\land", "\\Longrightarrow",
        "\\implies", "\\Rightarrow", "\\Longleftarrow", "\\Leftarrow", "\\iff",
        "\\Leftrightarrow", "\\top", "\\bot", "\\overline", "\\overrightarrow", "\\angle",
        "\\measuredangle", "\\triangle", "\\square", "\\ncong", "\\nsim", "\\nparallel",
        "\\perp", "\\not", "\\sum", "\\int", "\\cup", "\\cap", "\\biguplus", "\\bigoplus",
        "\\bigvee", "\\prod", "\\oint", "\\bigcap", "\\bigotimes", "\\bigwedge", "\\coprod",
        "\\iint", "\\bigcup", "\\bigodot", "\\bigsqcup", "\\leq", "\\geq", "\\leqslant",
        "\\geqslant", "\\prec", "\\succ", "\\preceq", "\\succeq", "\\ll", "\\gg", "\\lll",
        "\\ggg", "\\doteq", "\\equiv", "\\cong", "\\simeq", "\\sim", "\\propto", "\\neq",
        "\\ne", "\\notin", "\\nless", "\\ngtr", "\\nleq", "\\ngeq", "\\nleqslant",
        "\\ngeqslant", "\\nleqq", "\\ngeqq", "\\lneq", "\\gneq", "\\lneqq", "\\gneqq",
        "\\lvertneqq", "\\gvertneqq", "\\lnsim", "\\gnsim", "\\lnapprox", "\\gnapprox",
        "\\nprec", "\\nsucc", "\\npreceq", "\\nsucceq", "\\precneqq", "\\succneqq",
        "\\precnsim", "\\succnsim", "\\precnapprox", "\\succnapprox", "\\nsim", "\\ncong",
        "\\nshortmid", "\\nshortparallel", "\\nmid", "\\nparallel", "\\nvdash", "\\nvDash",
        "\\nVdash", "\\nVDash", "\\ntriangleleft", "\\ntriangleright", "\\ntrianglelefteq",
        "\\ntrianglerighteq", "\\nsubseteq", "\\nsupseteq", "\\nsubseteqq", "\\nsupseteqq",
        "\\subsetneq", "\\supsetneq", "\\varsubsetneq", "\\varsupsetneq", "\\subsetneqq",
        "\\supsetneqq", "\\varsubsetneqq", "\\varsupsetneqq", "\\sin", "\\arcsin", "\\csc",
        "\\arccsc", "\\cos", "\\arccos", "\\sec", "\\arcsec", "\\tan", "\\arctan", "\\cot",
        "\\arccot", "\\sinh", "\\cosh", "\\tanh", "\\coth", "\\maketitle", "\\indent",
        "\\noindent", "\\centering", "\\raggedright", "\\raggedleft", "\\clearpage",
        "\\cleardoublepage", "\\newline", "\\newpage", "\\smallskip", "\\medskip",
        "\\bigskip", "\\vfill", "\\hfill", "\\hrulefill", "\\dotfill", "\\normalsize",
        "\\small", "\\footnotesize", "\\scriptsize", "\\tiny", "\\large", "\\Large",
        "\\LARGE", "\\huge", "\\Huge", "\\normalfont", "\\em", "\\rm", "\\it", "\\bf",
        "\\sf", "\\tt", "\\sc", "\\sl", "\\rmfamily", "\\sffamily", "\\ttfamily",
        "\\upshape", "\\itshape", "\\slshape", "\\scshape", "\\mdseries", "\\bfseries",
        "\\selectfont")
    add_keys_to_hash(texmacro, 0,
        "\\tableofcontents", "\\listoftables", "\\listoffigures")
    add_keys_to_hash(texmacro, 1,
        "\\begin", "\\end", "\\documentclass", "\\documentstyle", "\\hyphenation",
        "\\pagestyle", "\\thispagestyle", "\\author", "\\date", "\\bibliographystyle",
        "\\bibliography", "\\pagenumbering", "\\markright", "\\includeonly",
        "\\includegraphics", "\\special", "\\label", "\\ref", "\\pageref", "\\bibitem",
        "\\eqlabel", "\\eqref", "\\hspace", "\\vspace", "\\addvspace", "\\newsavebox",
        "\\usebox", "\\newlength", "\\newcounter", "\\stepcounter", "\\refstepcounter",
        "\\usecounter", "\\fontfamily", "\\fontseries", "\\alph", "\\arabic", "\\fnsymbol",
        "\\roman", "\\value", "\\typeout", "\\typein", "\\cline")
    add_keys_to_hash(texmacro, 2,
        "\\newfont", "\\newtheorem", "\\sbox", "\\savebox", "\\rule", "\\markboth",
        "\\setlength", "\\addtolength", "\\settodepth", "\\settoheight", "\\settowidth",
        "\\setcounter", "\\addtocontents", "\\addtocounter", "\\fontsize")
    add_keys_to_hash(texmacro, 3, "\\addcontentsline")
    add_keys_to_hash(texmacro, 6, "\\DeclareFontShape")
    add_keys_to_hash(texmacro, ["[", "text", "ignore"],
        "\\cite", "\\nocite", "\\citep", "\\citet", "\\citeauthor", "\\citeyear",
        "\\citeyearpar", "\\citealp", "\\citealt", "\\Citep", "\\Citet", "\\Citealp",
        "\\Citealt", "\\Citeauthor")
    add_keys_to_hash(texmacro, ["ignore", "text"], "\\parbox", "\\raisebox")
    add_keys_to_hash(texmacro, ["otherword"], "\\marginpar", "\\footnote", "\\footnotetext")
    add_keys_to_hash(texmacro, ["header"],
        "\\title", "\\part", "\\chapter", "\\section", "\\subsection", "\\subsubsection",
        "\\paragraph", "\\subparagraph")
    add_keys_to_hash(texmacro, ["xxx", "xxx", "text"], "\\multicolumn")
    add_keys_to_hash(texmacro, ["xxx", "xxx"], "\\newcommand", "\\renewcommand")
    add_keys_to_hash(texmacro, ["xxx", "xxx", "xxx"], "\\newenvironment", "\\renewenvironment")

    texenvir = {}
    add_keys_to_hash(texenvir, "ignore",
        "titlepage", "tabbing", "tabular", "tabular*", "thebibliography", "lrbox")
    add_keys_to_hash(texenvir, "text",
        "document", "letter", "center", "flushleft", "flushright", "abstract", "quote",
        "quotation", "verse", "minipage", "description", "enumerate", "itemize", "list",
        "theorem", "thm", "lemma", "definition", "corollary", "example", "proof", "pf")
    add_keys_to_hash(texenvir, "inlinemath", "math")
    add_keys_to_hash(texenvir, "displaymath",
        "displaymath", "equation", "equation*", "eqnarray", "eqnarray*", "align",
        "align*", "array")
    add_keys_to_hash(texenvir, "float",
        "float", "picture", "figure", "figure*", "table", "table*")
    add_keys_to_hash(texenvir, "xall", "verbatim", "tikzpicture", "comment")

    add_keys_to_hash(texmacro, 1,
        "beginthebibliography", "beginlrbox", "beginminipage", "beginarray")
    add_keys_to_hash(texmacro, 2, "beginlist")
    add_keys_to_hash(texmacro, ["ignore"], "beginletter")
    add_keys_to_hash(texmacro, ["xxx"], "begintabular")
    add_keys_to_hash(texmacro, ["ignore", "xxx"], "begintabular*")
    add_keys_to_hash(texmacro, ["[", "text"],
        "begintheorem", "beginthm", "beginlemma", "begindefinition", "begincorollary",
        "beginexample", "beginproof", "beginpf")
    add_keys_to_hash(texmacro, ["nooptions"], "beginverbatim")

    texmacrocount = {"\\LaTeX": 1, "\\TeX": 1, "beginabstract": ["header", "headerword"]}

    texfileinclude = {"\\input": "input", "\\include": "texfile"}

    # Convert state keys to codes
    for h in (texpreamble, texpackageinc, texfloatinc, texmacro):
        for k, v in list(h.items()):
            h[k] = keyarray_to_state(v)
    for k, v in list(texmacrocount.items()):
        texmacrocount[k] = keyarray_to_cnt(v)
    for k, v in list(texenvir.items()):
        texenvir[k] = key_to_state(v)

    G.texpreamble = texpreamble
    G.texpackageinc = texpackageinc
    G.texfloatinc = texfloatinc
    G.texmacro = texmacro
    G.texmacrocount = texmacrocount
    G.texenvir = texenvir
    G.texfileinclude = texfileinclude

    _build_package_rules()


###### Define package specific rules
def _build_package_rules():
    def add_keys_to_hash(hash_, value, *keys):
        for k in keys:
            hash_[k] = value

    dp = G.default_packages
    dp["none"] = [" invalidmath"]
    dp["default"] = list(dp["none"]) + ["amsmath"]

    p = G.package_texmacro
    p["%incbib"] = {"\\bibliography": 1}
    p["amsmath"] = {"beginalignat": 1, "beginalignat*": 1,
                    "\\bordermatrix": ["ignore", "ignore"]}
    p["amsthm"] = {"\\newtheorem": ["ignore", "ignore"],
                   "\\newtheorem*": ["ignore", "ignore"],
                   "\\newtheoremstyle": ["ignore"] * 8,
                   "\\theoremstyle": ["ignore"]}
    p["babel"] = {"\\selectlanguage": 1, "\\foreignlanguage": ["ignore", "text"],
                  "beginotherlanguage": 1, "beginotherlanguage*": 1}
    p["cleveref"] = {
        "\\cref": ["ignore"], "\\Cref": ["ignore"],
        "\\cref*": ["ignore"], "\\Cref*": ["ignore"],
        "\\crefrange": ["ignore", "ignore"], "\\Crefrange": ["ignore", "ignore"],
        "\\crefrange*": ["ignore", "ignore"], "\\Crefrange*": ["ignore", "ignore"],
        "\\cpageref": ["ignore"], "\\Cpageref": ["ignore"],
        "\\cpagerefrange": ["ignore", "ignore"], "\\Cpagerefrange": ["ignore", "ignore"],
        "\\crefname": ["ignore", "ignore", "ignore"], "\\Crefname": ["ignore", "ignore", "ignore"],
        "\\crefformat": ["ignore", "ignore"], "\\Crefformat": ["ignore", "ignore"],
        "\\crefrangeformat": ["ignore", "ignore"], "\\Crefrangeformat": ["ignore", "ignore"],
        "\\crefmultiformat": ["ignore"] * 5, "\\Crefmultiformat": ["ignore"] * 5}
    p["color"] = {"\\textcolor": ["ignore", "text"], "\\color": 1, "\\pagecolor": 1,
                  "\\normalcolor": 0, "\\colorbox": ["ignore", "text"],
                  "\\fcolorbox": ["ignore", "ignore", "text"], "\\definecolor": 3,
                  "\\DefineNamedColor": 4}
    p["endnotes"] = {"\\endnote": ["oword"], "\\endnotetext": ["oword"],
                     "\\addtoendnotetext": ["oword"]}
    p["environ"] = {"\\NewEnviron": ["ignore", "ignore"]}
    p["etoolbox"] = {"\\apptocmd": ["xxx", "ignore", "ignore", "ignore"],
                     "\\pretocmd": ["xxx", "ignore", "ignore", "ignore"],
                     "\\patchcmd": ["xxx", "xxx", "xxx", "ignore", "ignore"]}
    p["fancyhdr"] = {"\\fancyhf": 1, "\\lhead": 1, "\\chead": 1, "\\rhead": 1,
                     "\\lfoot": 1, "\\cfoot": 1, "\\rfoot": 1}
    p["geometry"] = {"\\geometry": 1, "\\newgeometry": 1, "\\restoregeometry": 0,
                     "\\savegeometry": 1, "\\loadgeometry": 1}
    p["graphicx"] = {"\\DeclareGraphicsExtensions": 1, "\\graphicspath": 1,
                     "\\includegraphics": ["[", "ignore", "ignore"],
                     "\\includegraphics*": ["[", "ignore", "[", "ignore", "[", "ignore", "ignore"],
                     "\\rotatebox": 1, "\\scalebox": 1, "\\reflectbox": 1, "\\resizebox": 1}
    p["hyperref"] = {
        "\\hyperref": ["[", "ignore", "text"], "\\url": 1, "\\nolinkurl": 1,
        "\\href": ["ignore", "text"], "\\hyperlink": ["ignore", "text"],
        "\\hypertarget": ["ignore", "text"], "\\hyperbaseurl": 1,
        "\\hyperimage": ["ignore", "text"], "\\hyperdef": ["ignore", "ignore", "text"],
        "\\phantomsection": 0, "\\autoref": 1, "\\autopageref": 1, "\\hypersetup": 1,
        "\\urlstyle": 1, "\\pdfbookmark": 2, "\\currentpdfbookmark": 2,
        "\\subpdfbookmark": 2, "\\belowpdfbookmark": 2, "\\pdfstringref": 2,
        "\\texorpdfstring": ["text", "ignore"], "\\hypercalcbp": 1, "\\Acrobatmenu": 2}
    p["inputenc"] = {"\\inputencoding": 1}
    p["listings"] = {"\\lstset": ["ignore"], "\\lstinputlisting": ["ignore"]}
    p["mhchem"] = {"\\ce": ["ignore"]}
    p["psfig"] = {"\\psfig": 1}
    p["sectsty"] = {"\\allsectionsfont": 1, "\\partfont": 1, "\\chapterfont": 1,
                    "\\sectionfont": 1, "\\subsectionfont": 1, "\\subsubsectionfont": 1,
                    "\\paragraphfont": 1, "\\subparagraphfont": 1, "\\minisecfont": 1,
                    "\\partnumberfont": 1, "\\parttitlefont": 1, "\\chapternumberfont": 1,
                    "\\chaptertitlefont": 1, "\\nohang": 0}
    p["setspace"] = {"beginspacing": 1, "\\singlespacing": 0, "\\onehalfspacing": 0,
                     "\\doublespacing": 0, "\\setstretch": 1, "\\SetSinglespace": 1}
    p["tabularx"] = {"begintabularx": ["xx", "xxx"]}
    p["url"] = {"\\url": 1, "\\urldef": 2, "\\urlstyle": 1,
                "\\DeclareUrlCommand": ["ignore", "xxx"]}
    p["wrapfig"] = {"beginwrapfigure": 2, "beginwraptable": 2}
    p["xcolor"] = {"\\textcolor": ["ignore", "text"], "\\color": 1, "\\pagecolor": 1,
                   "\\normalcolor": 0, "\\colorbox": ["ignore", "text"],
                   "\\fcolorbox": ["ignore", "ignore", "text"], "\\definecolor": 3,
                   "\\DefineNamedColor": 4, "\\colorlet": 2}

    e = G.package_texenvir
    e["%incbib"] = {"thebibliography": "text"}
    e[" invalidmath"] = {}
    add_keys_to_hash(e[" invalidmath"], "inlinemath", "array")
    e["alltt"] = {"alltt": "xall"}
    e["amsmath"] = {}
    add_keys_to_hash(e["amsmath"], "displaymath",
        "multline", "multline*", "gather", "gather*", "align", "align*",
        "flalign", "flalign*", "alignat", "alignat*")
    add_keys_to_hash(e["amsmath"], "inlinemath",
        "aligned", "alignedat", "gathered", "split", "matrix", "bmatrix", "pmatrix",
        "Bmatrix", "vmatrix", "Vmatrix", "smallmatrix", "cases", "dcases",
        "subequations")
    e["babel"] = {"otherlanguage": "text", "otherlanguage*": "text"}
    e["comment"] = {"comment": "xxx"}
    e["listings"] = {"lstlisting": "xall"}
    e["setspace"] = {"singlespace": "text", "singlespace*": "text",
                     "onehalfspace": "text", "doublespace": "text", "spacing": "text"}
    e["tabularx"] = {"tabularx": "ignore"}
    e["wrapfig"] = {"wrapfigure": "float", "wraptable": "float"}

    mc = G.package_texmacrocount
    mc["%incbib"] = {"beginthebibliography": ["header", "hword"]}
    mc["hyperref"] = {"\\url": 1, "\\nolinkurl": 1}

    fi = G.package_texfileinclude
    fi["%incbib"] = {"\\bibliography": "<bbl>"}
    fi["import"] = {"\\import": "dir file", "\\subimport": "subdir file",
                    "\\inputfrom": "dir file", "\\subinputfrom": "subdir file",
                    "\\includefrom": "dir file", "\\subincludefrom": "subdir file"}
    fi["subfiles"] = {"\\subfile": "file"}

    G.package_subpackage = {"xparse": ["etoolbox"]}

    # Convert package rule values
    for pkg, h in list(G.package_texmacro.items()):
        for k, v in list(h.items()):
            h[k] = keyarray_to_state(v)
    for pkg, h in list(G.package_texenvir.items()):
        for k, v in list(h.items()):
            h[k] = key_to_state(v)
    for pkg, h in list(G.package_texmacrocount.items()):
        for k, v in list(h.items()):
            h[k] = keyarray_to_cnt(v)


###### Key conversion helpers
def key_to_state(key, tex=None):
    if isinstance(key, int):
        return key
    return key_convert(key.lower(), tex, G.key2state,
                       "Unknown state key {key} replaced by IGNORE.", STATE_IGNORE)


def keyarray_to_state(array, tex=None):
    return keyarray_convert(array, tex, key_to_state)


def key_to_cnt(key, tex=None):
    if isinstance(key, int):
        return key
    return key_convert(key.lower(), tex, G.key2cnt, "Unknown counter key {key} ignored.")


def keyarray_to_cnt(array, tex=None):
    return keyarray_convert(array, tex, key_to_cnt)


def key_convert(key, tex, map_, error, default=None):
    value = map_.get(key)
    if value is None:
        if tex is None:
            tex = G.main
        error = error.replace("{key}", key)
        error(tex, error)
        return default
    return value


def keyarray_convert(array, tex, conv):
    if isinstance(array, list):
        ar = []
        for key in array:
            cnt = conv(key, tex)
            if cnt is not None:
                ar.append(cnt)
        array = ar
    return array


def transition_to_content_state(tex, state):
    tr = G.transition2state.get(state)
    if tr is not None:
        if tr[1]:
            inc_count(tex, tr[1])
        return tr[0]
    return state


def remove_all_rules():
    G.texpackageinc = {}
    G.texpreamble = {}
    G.texfloatinc = {}
    G.texmacro = {}
    G.texmacrocount = {}
    G.texenvir = {}
    G.texfileinclude = {}
    G.included_packages = set()


def include_package(incpackage, tex=None):
    if incpackage in G.included_packages:
        return
    G.included_packages.add(incpackage)
    _add_package(G.texpackageinc, G.package_texpackageinc, incpackage, None, tex)
    _add_package(G.texpreamble, G.package_texpreamble, incpackage, keyarray_to_state, tex)
    _add_package(G.texfloatinc, G.package_texfloatinc, incpackage, keyarray_to_state, tex)
    _add_package(G.texmacro, G.package_texpackageinc, incpackage, keyarray_to_state, tex)
    _add_package(G.texmacro, G.package_texpreamble, incpackage, keyarray_to_state, tex)
    _add_package(G.texmacro, G.package_texfloatinc, incpackage, keyarray_to_state, tex)
    _add_package(G.texmacro, G.package_texmacro, incpackage, keyarray_to_state, tex)
    _add_package(G.texmacrocount, G.package_texmacrocount, incpackage, keyarray_to_cnt, tex)
    _add_package(G.texenvir, G.package_texenvir, incpackage, key_to_state, tex)
    _add_package(G.texfileinclude, G.package_texfileinclude, incpackage, None, tex)
    subpackages = G.package_subpackage.get(incpackage)
    if subpackages:
        for sub in subpackages:
            include_package(sub, tex)


def _add_package(target, source, name, convert, tex):
    sub = source.get(name)
    if sub:
        __add_to_hash(target, sub, convert, tex)


def __dummy(x, *args):
    return x


def __add_to_hash(target, source, convert, tex=None):
    if convert is None:
        convert = __dummy
    for key, val in source.items():
        target[key] = convert(val, tex)


###### TeX code handle
def get_main():
    return {"errorcount": 0, "errorbuffer": [], "warnings": {}}


def texcode(bincode, file, title=None):
    tex = _texcode_blank(file, title)
    _texcode_setcode(tex, bincode)
    more_texcode(tex)
    return tex


def _texcode_blank(file, title=None):
    if title is None and file is not None:
        title = "File: " + file
    tex = {"errorcount": 0, "warnings": {}, "filepath": file}
    if file is not None:
        if re.match(r"^<.+>$", file):
            tex["filename"] = file
        else:
            m = re.match(r"^(.*[\\/])([^\\/]+)$", file)
            if m:
                tex["dirpath"] = m.group(1)
                tex["filename"] = m.group(2)
            else:
                tex["dirpath"] = ""
                tex["filename"] = file
    tex["PATH"] = []
    tex["line"] = ""
    tex["next"] = None
    tex["type"] = None
    tex["style"] = None
    tex["printstate"] = None
    tex["eof"] = 0
    countsum = new_count(title)
    tex["countsum"] = countsum
    countsum["TeXcode"] = tex
    count = new_count("_top_")
    tex["subcount"] = count
    inc_count(tex, CNT_FILE)
    return tex


def _texcode_setcode(tex, bincode):
    tex["texcode"] = _prepare_texcode(tex, bincode)
    tex["texlength"] = len(tex["texcode"])


def _prepare_texcode(tex, texcode):
    texcode = _decode_texcode(tex, texcode)
    for key, value in G.substitutions.items():
        texcode = re.sub(r"(\w)" + re.escape(key), r"\1 " + value, texcode)
        texcode = re.sub(re.escape(key), value, texcode)
    return texcode


def _decode_texcode(tex, texcode):
    if G.encoding is not None:
        try:
            texcode = texcode.decode(G.encoding)
        except (UnicodeDecodeError, LookupError):
            error(tex, "Decoding file/text using the " + G.encoding + " encoding failed.")
    else:
        texcode, decoder = _guess_encoding(texcode)
        if decoder is None:
            error(tex, "Failed to identify encoding or incorrect encoding specified.")
            tex["encoding"] = "[FAILED]"
            return texcode
        __set_encoding_name(tex, decoder)
    texcode = re.sub(r"^\ufeff", "", texcode)
    if "\ufffd" in texcode:
        error(tex, "File/text was not valid " + decoder + " encoded.")
    return texcode


def _guess_encoding(texcode):
    for enc in G.encoding_guess_order:
        try:
            return texcode.decode(enc), enc
        except (UnicodeDecodeError, LookupError):
            continue
    return texcode, None


def __set_encoding_name(tex, enc):
    cur = tex.get("encoding")
    if enc is None:
        enc = "[FAILED]"
    if cur is None:
        pass
    elif enc == "ascii":
        enc = cur
    elif cur == "ascii":
        pass
    elif cur != enc:
        error(tex, "Mismatching encodings: " + cur + " versus " + enc + ".")
    tex["encoding"] = enc


def apply_substitution_rule(tex, frm, to):
    tex["line"] = re.sub(r"(\w)" + re.escape(frm) + r"\b\s*", r"\1 " + to, tex["line"])
    tex["line"] = re.sub(re.escape(frm) + r"\b\s*", to, tex["line"])
    tex["texcode"] = re.sub(r"(\w)" + re.escape(frm) + r"\b\s*", r"\1 " + to, tex["texcode"])
    tex["texcode"] = re.sub(re.escape(frm) + r"\b\s*", to, tex["texcode"])


def more_texcode(tex):
    if tex["texcode"] == "":
        return 0
    if G.option_fast:
        m = re.match(r"^(.*?(\r{2,}|\n{2,}|(\r\n){2,}))", tex["texcode"], re.S)
        if m:
            tex["line"] += m.group(1)
            tex["texcode"] = tex["texcode"][m.end():]
            return 1
    tex["line"] += tex["texcode"]
    tex["texcode"] = ""
    return 1


def prepend_code(tex, code, filename):
    prefix = "\n% --- Start of included file " + filename + "\n"
    suffix = "\n% --- End of included file " + filename + "\n"
    code = _decode_texcode(tex, code)
    tex["length"] = tex.get("length", 0) + len(code)
    tex["texcode"] = prefix + code + suffix + tex["line"] + tex["texcode"]
    tex["line"] = ""
    more_texcode(tex)


def texcode_insert_text(tex, code, filename, path):
    texstate = {"texcode": tex["line"] + tex["texcode"], "eof": tex["eof"],
                "PATH": tex["PATH"]}
    prefix = "\n% --- Start of included file " + filename + "\n"
    suffix = "\n% --- End of included file " + filename + "\n"
    code = _decode_texcode(tex, code)
    tex["length"] = tex.get("length", 0) + len(code)
    tex["texcode"] = prefix + code + suffix
    tex["line"] = ""
    more_texcode(tex)
    return texstate


def texcode_restore_state(tex, texstate):
    for key, value in texstate.items():
        tex[key] = value


def get_texsize(tex):
    return tex["texlength"]


###### TeX file reader
def texfile(filename, title=None):
    if filename == _STDIN_:
        header = "File from STDIN"
        bincode = _read_stdin()
    else:
        bincode = read_binary(filename)
        if bincode is None:
            return None
        header = "File: " + filename
    if G.printlevel is not None and G.printlevel > 0:
        formatprint(header + "\n", "h2")
        G.blankline = 0
    return texcode(bincode, filename, title)


def read_binary(filename):
    try:
        with open(filename, "rb") as fh:
            return fh.read()
    except OSError:
        return None


def _read_stdin():
    return sys.stdin.buffer.read()


###### Error handling
def note(tex, level, text, prefix=None, style=None):
    if G.printlevel is not None and G.printlevel >= level:
        if prefix is None:
            prefix = "%NOTE: "
        if style is None:
            style = "note"
        text = count_in_template(tex["subcount"], text)
        flush_next(tex)
        line_return(0, tex)
        print_style(prefix + text, style)
        flush_next(tex)
        G.blankline = -1


def assertion_note(tex, checktext, template):
    count = tex["subcount"]
    check = checktext.split(",")
    actual = []
    for i in range(len(check)):
        actual.append(get_count(count, i + 1))
    for i in range(len(check)):
        if check[i] != str(actual[i]):
            msg = template + " [expected:" + "+".join(check) + "; found: " + "+".join(map(str, actual)) + "]"
            note(tex, 0, msg, "%ASSERTION FAILED: ", "error")
            return 1
    return 0


def warning(tex, text):
    G.warnings[text] = G.warnings.get(text, 0) + 1
    tex["warnings"][text] = tex["warnings"].get(text, 0) + 1
    count = tex.get("subcount")
    if count:
        count["warnings"][text] = count["warnings"].get(text, 0) + 1


def error(tex, text, type_=None):
    if type_ is not None:
        text = type_ + ": " + text
    G.errorcount += 1
    tex["errorcount"] += 1
    count = tex.get("subcount")
    if count:
        count["errorcount"] += 1
    err = tex.get("errorbuffer")
    if err is not None:
        err.append(text)
    else:
        print_error(text)


def error_details(tex, text):
    sys.stderr.write(text + "\n")


def assert_(assertion, *args):
    if assertion:
        return 1
    error(*args)
    return 0


def print_error(text):
    line_return(1)
    if G.printlevel is not None and G.printlevel < 0:
        sys.stderr.write("ERROR: " + text + "\n")
    elif G.htmlstyle:
        sys.stderr.write("ERROR: " + text + "\n")
        print_style(text, "error")
    else:
        print_style("!!! " + text + " !!!", "error")
    line_return(1)


def flush_errorbuffer(source):
    err = source.get("errorbuffer")
    if not err:
        return
    for e in err:
        print_error(e)
    source["errorbuffer"] = None


###### Parsing routines
def parse(tex):
    if G.htmlstyle and G.printlevel is not None and G.printlevel > 0:
        print("<div class='parse'><p>\n")
    parse_all(tex)
    if G.htmlstyle and G.printlevel is not None and G.printlevel > 0:
        print("</p></div>\n")


def parse_all(tex, state=None):
    if state is None:
        state = STATE_TEXT
    while not tex["eof"]:
        _parse_unit(tex, state)


def _parse_unit(tex, state, end=None):
    simple_token = 0
    if state is None:
        assert_(False, tex, "Undefined parser state!", "BUG")
        sys.exit(1)
    state = transition_to_content_state(tex, state)
    _set_printstate(tex, state, end)
    if end is not None and end == _PARAM_:
        end = None
        simple_token = 1
    specarg = []
    while True:
        nxt = next_token(tex, simple_token)
        if nxt is None:
            break
        set_style(tex, "ignore")
        if state == STATE_MATH:
            set_style(tex, "math")
        if end is not None and end == nxt:
            return specarg
        if state == STATE_PREAMBLE and nxt == "\\begin" and re.match(r"^\{\s*document\s*\}", tex["line"]):
            state = STATE_TEXT
        if state == STATE_EXCLUDE_ALL:
            pass
        elif tex["type"] == TOKEN_SPACE:
            flush_next(tex, " ")
        elif nxt == "{":
            set_style(tex, "ignore")
            specarg.extend(_parse_unit(tex, state, "}"))
            set_style(tex, "ignore")
        elif nxt == "}":
            error(tex, "Encountered } without corresponding {.")
        elif tex["type"] == TOKEN_TC:
            _parse_tc(tex, nxt)
        elif state == STATE_SPECIAL_ARGUMENT:
            set_style(tex, "specarg")
            specarg.append(nxt)
        elif tex["type"] == TOKEN_WORD:
            st = _wordtype_state(tex, state, nxt)
            cnt = state_text_cnt(st)
            if cnt:
                _process_word(tex, nxt, st)
                inc_count(tex, cnt)
                set_style(tex, state_to_style(st))
        elif state == STATE_EXCLUDE_STRONGER:
            set_style(tex, "ignore")
        elif nxt == "\\documentclass":
            set_style(tex, "document")
            _parse_documentclass_params(tex)
            while not tex["eof"]:
                specarg.extend(_parse_unit(tex, STATE_PREAMBLE))
        elif tex["type"] == TOKEN_MACRO:
            _parse_macro(tex, nxt, state)
        elif nxt == "$":
            _parse_math(tex, state, CNT_COUNT_INLINEMATH, "$")
        elif nxt == "$$":
            if not (end is not None and end == "$"):
                _parse_math(tex, state, CNT_COUNT_DISPLAYMATH, "$$")
        elif simple_token:
            set_style(tex, "ignore")
        if end is None:
            return specarg
    if end is not None:
        error(tex, "Reached end of file while waiting for " + end + ".")
    return specarg


def _set_printstate(tex, state, end):
    if G.printlevel is not None and G.printlevel >= 4:
        tex["printstate"] = state_to_text(state)


def _wordtype_state(tex, state, word):
    rules = G.wordtype2state.get(state)
    if rules:
        for reg, wtst in rules:
            if reg.match(word):
                return wtst
    return state


def _process_word(tex, word, state):
    G.word_freq[word] = G.word_freq.get(word, 0) + 1


def _parse_macro(tex, nxt, state):
    macro = [nxt]
    label = G.breakpoints.get(nxt)
    if label:
        m = re.match(r"^[*]?(\s*\[.*?\])*\s*\{((.|\{.*\})*)\}", tex["line"])
        if m:
            label = label + ": " + m.group(2)
        next_subcount(tex, label)
    if state == STATE_MATH:
        set_style(tex, "mathcmd")
    elif state == STATE_SPECIAL_ARGUMENT:
        set_style(tex, "specarg")
    else:
        set_style(tex, "cmd" if state_is_text(state) else "exclcmd")
    if nxt == "\\begin" and state_inc_envir(state):
        _parse_envir(tex, state)
        macro.append("<envir>")
    elif nxt == "\\end" and state_inc_envir(state):
        error(tex, "Encountered \\end without corresponding \\begin")
        macro.append(STRING_ERROR)
    elif nxt == "\\verb":
        _parse_verb_region(tex, state)
    elif state_is_parsed(state) and nxt in G.texpackageinc:
        set_style(tex, "document")
        macro.extend(__gobble_macro_parms(tex, G.texpackageinc[nxt], __STATE_NULL,
                                          _parse_include_argument))
        macro.append("<package>")
    elif state_is_parsed(state) and nxt in G.texfileinclude:
        set_style(tex, "cmd")
        substat = G.texmacro.get("@pre" + nxt)
        if substat is not None:
            __gobble_macro_parms(tex, substat, state)
        __count_macrocount(tex, nxt, state)
        _parse_include_file(tex, state, G.texfileinclude[nxt])
        macro.append("<filespec>")
        substat = G.texmacro.get("@post" + nxt)
        if substat is not None:
            __gobble_macro_parms(tex, substat, state)
    elif state == STATE_FLOAT and nxt in G.texfloatinc:
        set_style(tex, "cmd")
        macro.extend(__gobble_macro_parms(tex, G.texfloatinc[nxt], __STATE_NULL))
    elif state == STATE_PREAMBLE and nxt in G.texpreamble:
        set_style(tex, "cmd")
        __count_macrocount(tex, nxt, STATE_TEXT)
        macro.extend(__gobble_macro_parms(tex, G.texpreamble[nxt], __STATE_NULL))
    elif state_is_exclude(state):
        macro.extend(__gobble_options(tex))
        macro.append("/*ignored*/")
    elif nxt == "\\(":
        _parse_math(tex, state, CNT_COUNT_INLINEMATH, "\\)")
    elif nxt == "\\[":
        _parse_math(tex, state, CNT_COUNT_DISPLAYMATH, "\\]")
    elif re.match(r"^\\(def|edef|gdef|xdef)$", nxt):
        m = re.match(r"^([^\{]*)\{", tex["line"])
        if m:
            tex["line"] = "{" + tex["line"][m.end():]
        flush_next(tex)
        print_style(m.group(1) if m else "", "ignore")
        _parse_unit(tex, STATE_EXCLUDE_STRONG)
        macro.append("<macro>")
        macro.append(STRING_PARAMETER)
    elif nxt in G.texmacro:
        __count_macrocount(tex, nxt, state)
        macro.extend(__gobble_macro_parms(tex, G.texmacro[nxt], state))
    elif __count_macrocount(tex, nxt, state) is not None:
        pass
    elif re.match(r"^\\[^\w\_]$", nxt):
        macro.extend(__gobble_options(tex))
        macro.append("/*symbol*/")
    else:
        macro.extend(__gobble_options(tex))
        macro.append("/*defaultrule*/")
    key = "".join(macro)
    G.macro_usage[key] = G.macro_usage.get(key, 0) + 1


def _parse_tc(tex, nxt):
    set_style(tex, "tc")
    flush_next(tex)
    m = re.match(r"^%+TC:\s*(\w+)\s*", nxt, re.I)
    if not m:
        assert_(False, tex, "TC command should have format %TC:instruction [[parameters]]")
        return
    instr = m.group(1).lower()
    rest = nxt[m.end():]
    if instr == "break":
        next_subcount(tex, rest)
    elif instr in ("incbib", "includebibliography"):
        G.include_bibliography = 1
        apply_include_bibliography()
    elif instr == "ignore":
        __gobble_tc_ignore(tex)
    elif instr == "endignore":
        error(tex, "%TC:endignore without corresponding %TC:ignore.")
    elif instr == "newtemplate":
        G.outputtemplate = ""
    elif instr == "template":
        G.outputtemplate = (G.outputtemplate or "") + rest
    elif instr == "usepackage":
        assert_(re.search(r"[\w\s,]+", rest), tex,
                "Expected list of packaches: %TC:usepackage {packages}")
        for pkg in re.split(r"[\s,]+", rest):
            if pkg:
                include_package(pkg, tex)
    elif instr == "insert":
        tex["line"] = "\n" + rest + tex["line"]
    elif instr == "subst":
        m2 = re.match(r"^(\S+)\s*(\S.*)?$", rest)
        if m2:
            frm = m2.group(1)
            to = m2.group(2) or ""
            G.substitutions[frm] = to
            apply_substitution_rule(tex, frm, to)
        else:
            error(tex, "Invalid %TC:subst format.")
    elif instr == "newcounter":
        m2 = re.match(r"^(\w+)(=(\w+))?\s*", rest)
        if not m2:
            assert_(False, tex, "Expected format: %TC:newcounter {key}[={like-key}] {description}")
            return
        key = m2.group(1)
        like = m2.group(3)
        desc = rest[m2.end():]
        if desc == "":
            desc = key
        add_new_counter(key, desc, like)
    elif instr == "wordtype":
        m2 = re.match(r"^(\w+)\s+(\w+)\s+(\w+)\s*$", rest)
        if not m2:
            assert_(False, tex, "Expected format: %TC:wordtype {parse-state} {wordtype} {count-state}")
            return
        st = key2state_or_none(m2.group(1), tex)
        if st is None:
            return
        reg = G.wordtype.get(m2.group(2))
        if reg is None:
            assert_(False, tex, "Invalid word type: " + m2.group(2))
            return
        wtst = key2state_or_none(m2.group(3), tex)
        if wtst is None:
            return
        G.wordtype2state.setdefault(st, []).append((reg, wtst))
    elif instr == "log":
        note(tex, 1, rest)
    elif instr == "assert":
        m2 = re.match(r"^(\d+(,\d+)*)(\s+(.*))?$", rest)
        if not m2:
            assert_(False, tex, "Expected format: %TC:assert count+count+... {text or template}")
            return
        template = m2.group(4) or "Words counted: {w} in text, {hw} in headers, {ow} other."
        assertion_note(tex, m2.group(1), template)
    else:
        m2 = re.match(r"^([\\]*\S+)\s+([^\s]+)(\s+(-?\w+))?", rest)
        if m2:
            tc_macro_param_option(tex, instr, m2.group(1), m2.group(2), m2.group(4))
        else:
            error(tex, "Invalid TC command: " + instr)


def key2state_or_none(key, tex):
    st = G.key2state.get(key.lower())
    if st is None:
        error(tex, "Unknown state key " + key + " replaced by IGNORE.")
        return STATE_IGNORE
    return st


def _parse_math(tex, state, cnt, end):
    if state_is_text(state):
        localstyle = "mathgroup"
        inc_count(tex, cnt)
    else:
        localstyle = "exclmath"
    set_style(tex, localstyle)
    _parse_unit(tex, STATE_MATH, end)
    set_style(tex, localstyle)


def _parse_verb_region(tex, state):
    __gobble_macro_modifier(tex)
    set_style(tex, "ignore")
    m = re.match(r"^([^\s])", tex["line"])
    if not m:
        assert_(False, tex, "Invalid \\verb: delimiter required.")
        return
    dlm = m.group(1)
    tex["line"] = tex["line"][1:]
    print_style(dlm, "cmd")
    m2 = re.match(r"^([^\Q" + re.escape(dlm) + r"\E]*)(\Q" + re.escape(dlm) + r"\E)", tex["line"])
    if not m2:
        assert_(False, tex, "Invalid \\verb: could not find ending delimiter (" + dlm + ").")
        return
    tex["line"] = tex["line"][m2.end():]
    print_style(m2.group(1), "ignore")
    print_style(m2.group(2), "cmd")


def _parse_envir(tex, state):
    localstyle = "envir" if state_is_text(state) else "exclenv"
    flush_next_gobble_space(tex, localstyle, state)
    m = re.match(r"^\{([^\{\}\s]+)\}[ \t\r\f]*", tex["line"])
    if m:
        envirname = m.group(1)
        tex["line"] = tex["line"][m.end():]
        macro = ["<envir:" + envirname + ">"]
        print_style("{" + envirname + "}", localstyle)
        nxt = PREFIX_ENVIR + envirname
        __count_macrocount(tex, nxt, state)
        if state == STATE_FLOAT and nxt in G.texfloatinc:
            substat = G.texfloatinc[nxt]
            state = __STATE_NULL
            localstyle = "envir"
            macro.extend(__gobble_macro_parms(tex, substat, __STATE_NULL))
        elif nxt in G.texmacro:
            macro.extend(__gobble_macro_parms(tex, G.texmacro[nxt], __STATE_NULL))
        else:
            macro.extend(__gobble_options(tex))
        key = "".join(macro)
        G.macro_usage[key] = G.macro_usage.get(key, 0) + 1
    else:
        envirname = "???"
        error(tex, "Encountered \\begin without environment name provided.")
        key = "<envir:???>"
        G.macro_usage[key] = G.macro_usage.get(key, 0) + 1

    substat = G.texenvir.get(envirname)
    if substat is None:
        substat = state
        if G.strictness >= 1:
            warning(tex, "Using default rule for environment " + envirname)
    else:
        substat = __new_state(substat, state)
    if state_inc_envir(substat):
        _parse_unit(tex, substat, "\\end")
        flush_next_gobble_space(tex, localstyle, state)
        m = re.match(r"^\{([^\{\}\s]+)\}[ \t\r\f]*", tex["line"])
        if m:
            tex["line"] = tex["line"][m.end():]
            print_style("{" + m.group(1) + "}", localstyle)
            assert_(envirname == m.group(1), tex,
                    "Environment \\begin{" + envirname + "} ended with \\end{" + m.group(1) + "}.")
        else:
            error(tex, "Environment ended while waiting for \\end{" + envirname + "}.")
    else:
        while not tex["eof"]:
            _parse_unit(tex, substat, "\\end")
            m = re.match(r"^(\s*)(\{" + re.escape(envirname) + r"\})[ \t\r\f]*", tex["line"])
            if m:
                flush_next(tex, localstyle, state)
                print_style(m.group(1), localstyle)
                print_style(m.group(2), localstyle)
                tex["line"] = tex["line"][m.end():]
                return


def _parse_include_file(tex, state, includetype):
    include = state_is_parsed(state)
    style = "fileinc" if include else "ignore"
    file = None
    params = {}
    flush_next(tex)
    params["<type>"] = includetype
    params["SUFFICES"] = [""]
    if includetype == "<bbl>":
        _parse_include_bbl(tex, state, params)
        return
    elif includetype == "input":
        m = (re.match(r"^(\s*\{([^\{\}\s]+)\})", tex["line"])
             or re.match(r"^(\s*([^\{\}\%\\\s]+))", tex["line"])
             or re.match(r"^(\s*\{(.+?)\})", tex["line"]))
        if not m:
            error(tex, "Failed to identify file name.")
            return
        tex["line"] = tex["line"][m.end():]
        print_style(m.group(1), style)
        file = m.group(2)
        if not re.search(r"\.tex$", file, re.I):
            params["SUFFICES"] = [".tex", ""]
    else:
        for param in re.split(r"\s+|,", includetype):
            if re.match(r"^<.*>$", param):
                continue
            m = re.search(r"(\s*\{)([^\{\}\%]*)(\})", tex["line"])
            if not m:
                error(tex, "Failed to identify file parameter " + param + ".")
                return
            tex["line"] = tex["line"][m.end():]
            print_style(m.group(1), "ignore")
            print_style(m.group(2), style)
            print_style(m.group(3), "ignore")
            if param == "file":
                file = m.group(2)
                if not re.search(r"\.tex$", file, re.I):
                    params["SUFFICES"] = [".tex", ""]
            elif param == "texfile":
                file = m.group(2) + ".tex"
            else:
                params[param] = m.group(2)
    if file is None:
        error(tex, "Undefined file name.")
    elif G.includeTeX and include:
        include_file(tex, state, file, params)


def _parse_include_bbl(tex, state, params):
    if G.include_bibliography and state_is_text(state):
        filename = tex["filename"]
        filename = re.sub(r"(\.tex)?$", ".bbl", filename, flags=re.I)
        include_file(tex, state, filename, params)


def _parse_include_package(tex):
    set_style(tex, "document")
    m = re.match(r"^\{(([\w\-]+)(\s*,\s*[\w\-]+)*)\}", tex["line"])
    if m:
        tex["line"] = tex["line"][m.end():]
        print_style("{" + m.group(1) + "}", "document")
        for pkg in re.split(r"\s*,\s*", m.group(1)):
            key = "<package:" + pkg + ">"
            G.macro_usage[key] = G.macro_usage.get(key, 0) + 1
            include_package(pkg, tex)
    else:
        _parse_unit(tex, STATE_IGNORE)
        error(tex, "Could not recognise package list, ignoring it instead.")


def _parse_include_argument(tex, *args):
    args_ = "".join(args)
    set_style(tex, "document")
    for pkg in re.split(r"\s*,\s*", args_):
        key = "<package:" + pkg + ">"
        G.macro_usage[key] = G.macro_usage.get(key, 0) + 1
        include_package(pkg, tex)


def _parse_documentclass_params(tex):
    __gobble_option(tex)
    m = re.match(r"^(\{\s*([^\{\}\s]+)\s*\})", tex["line"])
    if m:
        tex["line"] = tex["line"][m.end():]
        print_style(m.group(1), "document")
        key = "<documentclass:" + m.group(2) + ">"
        G.macro_usage[key] = G.macro_usage.get(key, 0) + 1
        include_package("class%" + m.group(2), tex)
    else:
        _parse_unit(tex, STATE_IGNORE)
        error(tex, "Could not identify document class.")


def __count_macrocount(tex, nxt, state):
    def_ = G.texmacrocount.get(nxt)
    if def_ is None:
        return None
    if isinstance(def_, list):
        set_style(tex, state_to_style(state))
        flush_next(tex)
        for cnt in def_:
            if cnt == CNT_WORDS_TEXT:
                cnt = state_text_cnt(state)
            inc_count(tex, cnt)
    else:
        cnt = state_text_cnt(state)
        if cnt:
            set_style(tex, state_to_style(state))
            flush_next(tex)
            inc_count(tex, cnt, def_)
    return def_


def __gobble_option(tex):
    flush_next_gobble_space(tex)
    m = re.match("^(" + G.macro_option_pattern + ")", tex["line"])
    if m:
        print_style(m.group(1), "option")
        tex["line"] = tex["line"][m.end():]
        return m.group(1)
    return None


def __gobble_options(tex):
    n = 0
    while __gobble_option(tex):
        n += 1
    return [STRING_GOBBLED_OPTION] * n


def __gobble_macro_modifier(tex):
    flush_next(tex)
    m = re.match(r"^(\*)", tex["line"])
    if m:
        print_style(m.group(1), "option")
        tex["line"] = tex["line"][1:]
        return m.group(1)
    return None


def __gobble_macro_parms(tex, parm, oldstat, specarghandler=None):
    ret = []
    if isinstance(parm, list):
        n = len(parm)
    else:
        n = parm
        parm = [STATE_IGNORE] * n
    if n > 0:
        mod = __gobble_macro_modifier(tex)
        if mod is not None:
            ret.append(mod)
    auto_gobble_options = 1
    j = 0
    while j < n:
        p = parm[j]
        if p == _STATE_OPTION:
            j += 1
            p = parm[j] if j < n else STATE_IGNORE
            m = re.match(r"^(\s*\[)", tex["line"])
            if m:
                tex["line"] = tex["line"][m.end():]
                flush_next_gobble_space(tex)
                print_style(m.group(1), "optparm")
                ret.append(STRING_OPTIONAL_PARAM)
                _parse_unit(tex, __new_state(p, oldstat), "]")
                set_style(tex, "optparm")
        elif p == _STATE_NOOPTION:
            auto_gobble_options = 0
        elif p == _STATE_AUTOOPTION:
            auto_gobble_options = 1
        else:
            if auto_gobble_options:
                ret.extend(__gobble_options(tex))
            ret.append(STRING_PARAMETER)
            specarg = _parse_unit(tex, __new_state(p, oldstat), _PARAM_)
            if p == STATE_SPECIAL_ARGUMENT and specarghandler is not None:
                specarghandler(tex, *specarg)
        j += 1
    if auto_gobble_options:
        ret.extend(__gobble_options(tex))
    return ret


def __gobble_tc_ignore(tex):
    set_style(tex, "ignore")
    _parse_unit(tex, STATE_EXCLUDE_ALL, "%TC:endignore")
    set_style(tex, "tc")
    flush_next(tex)


def __new_state(substat, oldstat):
    if oldstat is None:
        return substat
    for st in G.state_first_priority:
        if oldstat == st or substat == st:
            return st
    for st in G.state_mid_priority:
        if substat == st:
            return st
    for st in G.state_mid_priority:
        if oldstat == st:
            return st
    for st in G.state_last_priority:
        if oldstat == st or substat == st:
            return st
    error(G.main, "Could not determine new state in __new_state!", "BUG")
    return oldstat


###### Tokenisation routines
def next_token(tex, simple_token=None):
    if simple_token is None:
        simple_token = 0
    style = tex["style"]
    if tex["next"] is not None:
        print_style(tex["next"], tex["style"])
    tex["style"] = None
    while True:
        nxt = _get_next_token(tex, simple_token)
        if nxt is None:
            return None
        type_ = tex["type"]
        if type_ == TOKEN_COMMENT:
            print_style(nxt, "comment")
        elif type_ == TOKEN_LINEBREAK:
            if G.printlevel is not None and G.printlevel > 0:
                line_return(-1, tex)
        else:
            return nxt


def _get_next_token(tex, simple_token):
    while not tex["eof"]:
        ch = tex["line"][:1]
        if ch == "":
            if not more_texcode(tex):
                tex["eof"] = 1
            continue
        elif ch in " \t\f":
            m = re.match(r"^([ \t\f]+)", tex["line"])
            tex["line"] = tex["line"][m.end():]
            return __set_token(tex, m.group(1), TOKEN_SPACE)
        elif ch in "\n\r":
            m = re.match(r"^(\r\n?|\n)", tex["line"])
            tex["line"] = tex["line"][m.end():]
            return __set_token(tex, m.group(1), TOKEN_LINEBREAK)
        elif not simple_token and G.word_pattern and (m := re.match("(" + G.word_pattern + ")", tex["line"])):
            tex["line"] = tex["line"][m.end():]
            return __set_token(tex, m.group(1), TOKEN_WORD)
        elif simple_token and (m := re.match(r"^(\w)", tex["line"])):
            match = m.group(1)
            tex["line"] = tex["line"][1:]
            if G.word_pattern and re.match("^" + G.word_pattern + "$", match):
                return __set_token(tex, match, TOKEN_WORD)
            return __set_token(tex, match, TOKEN_SYMBOL)
        elif ch == "\\":
            m = re.match(r"^(\\[\{\}%])", tex["line"])
            if m:
                tex["line"] = tex["line"][m.end():]
                return __set_token(tex, m.group(1), TOKEN_SYMBOL)
            m = re.match(r"^(\\([a-zA-Z@]+|[^a-zA-Z@]))", tex["line"])
            if m:
                tex["line"] = tex["line"][m.end():]
                return __set_token(tex, m.group(1), TOKEN_MACRO)
            return __get_chtoken(tex, ch, TOKEN_END)
        elif ch == "$":
            m = re.match(r"^(\$\$?)", tex["line"])
            tex["line"] = tex["line"][m.end():]
            return __set_token(tex, m.group(1), TOKEN_MATH)
        elif ch in "{}":
            return __get_chtoken(tex, ch, TOKEN_BRACE)
        elif ch in "[]":
            return __get_chtoken(tex, ch, TOKEN_BRACKET)
        elif ch in "'\"`:.,()[]!+-*=/^_@<>~#&":
            return __get_chtoken(tex, ch, TOKEN_SYMBOL)
        elif ch == "%":
            m = re.match(r"^(\%+TC:\s*endignore\b[^\r\n\%]*)", tex["line"], re.I)
            if m:
                tex["line"] = tex["line"][m.end():]
                __set_token(tex, m.group(1), TOKEN_TC)
                return "%TC:endignore"
            m = re.match(r"^(\%+[tT][cC]:([^\r\n\%]|[^\s]\%)*)", tex["line"])
            if m:
                tex["line"] = tex["line"][m.end():]
                return __set_token(tex, m.group(1), TOKEN_TC)
            m = re.match(r"^(\%+[^\r\n]*)", tex["line"])
            if m:
                tex["line"] = tex["line"][m.end():]
                return __set_token(tex, m.group(1), TOKEN_COMMENT)
            return __get_chtoken(tex, ch, TOKEN_COMMENT)
        else:
            return __get_chtoken(tex, ch, TOKEN_END)
    return None


def __set_token(tex, nxt, type_):
    tex["next"] = nxt
    tex["type"] = type_
    return nxt


def __get_chtoken(tex, ch, type_):
    tex["line"] = tex["line"][1:]
    tex["next"] = ch
    tex["type"] = type_
    return ch


###### Count handling routines
def new_count(title):
    cnt = [0] * G.size_cnt
    return {"counts": cnt, "title": title, "subcounts": [], "errorcount": 0,
            "warnings": {}}


def update_count_size(count):
    counts = count["counts"]
    while len(counts) < G.size_cnt:
        counts.append(0)


def inc_count(tex, cnt, value=None):
    count = tex["subcount"]
    if value is None:
        value = 1
    count["counts"][cnt] += value


def get_count(count, cnt):
    counts = count["counts"]
    if cnt < len(counts):
        return counts[cnt]
    return 0


def get_sum_count(count):
    total = 0
    for i in range(len(G.sumweights) - 1, 0, -1):
        if G.sumweights[i]:
            total += get_count(count, i) * G.sumweights[i]
    return total


def number_of_subcounts(count):
    subcounts = count.get("subcounts")
    if subcounts:
        return len(subcounts)
    return 0


def number_of_warnings(count):
    n = 0
    for m in count["warnings"].values():
        n += m
    return n


def number_of_distinct_warnings(count):
    return len(count["warnings"])


def _count_is_null(count):
    title = count.get("title")
    if not title or not title.startswith("_"):
        return 0
    for i in range(1, G.size_cnt):
        if get_count(count, i) > 0:
            return 0
    if count["warnings"]:
        return 0
    if count["errorcount"]:
        return 0
    return 1


def _add_to_count(a, b):
    update_count_size(a)
    update_count_size(b)
    for i in range(G.size_cnt):
        a["counts"][i] += b["counts"][i]
    for text, n in list(a["warnings"].items()):
        a["warnings"][text] += n
    a["errorcount"] += b["errorcount"]


def next_subcount(tex, title=None):
    add_to_total(tex["countsum"], tex["subcount"])
    tex["subcount"] = new_count(title)
    return tex["countsum"]


def add_to_total(total, count):
    _add_to_count(total, count)
    if _count_is_null(count):
        return
    total["subcounts"].append(count)
    count["parentcount"] = total


###### Result output routines
def close_output():
    if G.htmlstyle == HTML_FULL:
        html_tail()


def report_errors():
    if G.outputtemplate is not None:
        return
    if not G.briefsum and not G.totalflag and G.printlevel is not None and G.printlevel >= 0:
        for w in G.warnings:
            formatprint(w, "p", "nb")
            print()
    if G.errorcount == 0:
        return
    if G.briefsum and G.totalflag:
        print(" ", end="")
    if G.htmlstyle:
        print("<div class='error'><p>\n")
        print("There were " + str(G.errorcount) + " error(s) reported!\n")
        print("</p></div>\n")
    elif G.briefsum and G.totalflag:
        print("(errors:" + str(G.errorcount) + ")", end="")
    else:
        print("(errors:" + str(G.errorcount) + ")")


def print_word_freq():
    regs = {}
    for cg in G.alphabet_scripts + G.logogram_scripts:
        regs[cg] = cg
    total = 0
    freq = {}
    word = {}
    for w, n in G.word_freq.items():
        wd = w.lower()
        freq[wd] = freq.get(wd, 0) + n
        total += n
        word[wd] = __lc_merge(w, word.get(wd))
    if G.htmlstyle:
        print("<table class='stat'>\n<thead>\n")
    __print_word_freq("Word", "Freq", "th")
    if G.htmlstyle:
        print("</thead>\n")
    if G.option_word_class_freq > 0:
        cls = {}
        for wd, f in freq.items():
            c = __word_class(wd, regs)
            cls[c] = cls.get(c, 0) + f
        __print_sorted_freqs("langstat", cls)
    if G.htmlstyle:
        print("<tbody class='sumstat'>\n")
    __print_word_freq("All words", total, "td", "sum")
    if G.htmlstyle:
        print("</tbody>\n")
    if G.option_word_freq > 0:
        __print_sorted_freqs("wordstat", freq, word, G.option_word_freq)
    if G.htmlstyle:
        print("</table>\n")


def __lc_merge(w, w2):
    if w2 is not None:
        for i in range(len(w) - 1, -1, -1):
            if w[i] != w2[i]:
                w = w[:i] + w[i].lower() + w[i + 1:]
    return w


def __word_class(wd, regs):
    classes = []
    wd = re.sub(r"\\\w+(\{\})?", "\\\\{}", wd)
    for name in regs:
        if any(_property_match(regs[name], c) for c in wd):
            classes.append(name)
    cl = "+".join(classes)
    if not cl:
        if "\\" in wd:
            cl = "(macro)"
        else:
            cl = "(unidentified)"
    return cl


def __print_sorted_freqs(class_, freq, word=None, min_=0):
    total = 0
    if G.htmlstyle:
        print("<tbody class='" + class_ + "'>\n")
    else:
        print("---")
    for wd in sorted(freq, key=lambda k: -freq[k]):
        w = word[wd] if word is not None else wd
        f = freq[wd]
        if f >= min_:
            total += f
            __print_word_freq(w, f)
    if min_ > 0:
        __print_word_freq("Sum of subset", total, "td", "sum")
    if G.htmlstyle:
        print("</tbody>\n")


def __print_word_freq(w, freq, tag=None, class_=None):
    if tag is None:
        tag = "td"
    cls = " class='" + class_ + "'" if class_ else ""
    if G.htmlstyle:
        print("<tr" + cls + "><" + tag + ">" + w + "</" + tag + "><" + tag + ">" + str(freq) + "</" + tag + "></tr>")
    else:
        print(w + ": " + str(freq))


def print_macro_stat():
    if G.htmlstyle:
        print("<table class='stat'>\n<thead>\n")
    __print_word_freq("Macro/envir", "Freq", "th")
    if G.htmlstyle:
        print("</thead>\n")
    if G.htmlstyle:
        print("<tbody class='macrostat'>\n")
    for name in sorted(G.macro_usage):
        freq = G.macro_usage[name]
        name = text_to_printable(name)
        name = text_to_print(name)
        if G.htmlstyle:
            print("<tr><td>" + name + "</td><td>" + str(freq) + "</td></tr>")
        else:
            print(name + ": " + str(freq))
    if G.htmlstyle:
        print("</tbody>\n")
    if G.htmlstyle:
        print("</table>\n")


###### Printing routines
def print_with_style(text, style, colour):
    if style == " ":
        sys.stdout.write(text_to_print(text))
    elif G.htmlstyle:
        sys.stdout.write("<span class='" + style + "'>" + text_to_print(text) + "</span>")
    else:
        sys.stdout.write(ansiprint(text_to_print(text), colour))
        if re.search(G.separatorstyleregex, style):
            sys.stdout.write(G.separator)


def ansiprint(text, colour):
    codes = {
        "bold": 1, "red": 31, "green": 32, "yellow": 33, "blue": 34,
        "magenta": 35, "cyan": 36, "white": 37, "underline": 4}
    seq = []
    for c in colour.split():
        if c in codes:
            seq.append(str(codes[c]))
    if not seq:
        return text
    return "\033[" + ";".join(seq) + "m" + text + "\033[0m"


def text_to_print(text):
    text = "".join(text)
    if G.htmlstyle:
        text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        text = re.sub(r"[ \t]{2}", "&nbsp; ", text)
    elif G.texcodeoutput:
        text = text.replace("\\", "\\textbackslash\u00a4")
        text = re.sub(r"([%\{\}])", r"\\\1", text)
        text = text.replace("\u00a4", "{}")
    return text


def convert_to_charcode(ch):
    return "&#" + str(ord(ch)) + ";"


def text_to_printable(text):
    return re.sub(r"([^\x20-\x7e\u00a0-\uffff])",
                  lambda m: convert_to_charcode(m.group(1)), text)


def formatprint(text, tag=None, class_=None):
    m = re.search(r"(\r\n?|\n)$", text)
    brk = bool(m)
    if m:
        text = text[:m.start()]
    if G.htmlstyle and tag is not None:
        out = "<" + tag
        if class_:
            out += " class='" + class_ + "'"
        out += ">" + text_to_print(text) + "</" + tag + ">"
        sys.stdout.write(out)
    else:
        sys.stdout.write(text_to_print(text))
    if brk:
        print()


def linebreak():
    if G.htmlstyle:
        print("<br>\n", end="")
    else:
        print()


def print_count(count, class_=None, title=None):
    line_return(0)
    if G.htmlstyle:
        print("<div class='" + (class_ or "count") + "'>\n")
    if title is not None:
        formatprint(title + "\n", "h2")
    if G.outputtemplate:
        _print_count_template(count, G.outputtemplate)
    elif G.briefsum and G.sumweights:
        _print_sum_count(count)
    elif G.briefsum:
        if G.htmlstyle:
            print("<p class='count'>")
        _print_count_brief(count)
        if G.htmlstyle:
            print("</p>\n")
    else:
        _print_count_details(count)
    if G.htmlstyle:
        print("</div>\n")


def __count_and_header(count):
    header = __count_header(count)
    return count, header


def __count_header(count):
    return count.get("title") or "Word count"


def _print_sum_count(count, header=None):
    count, header = __count_and_header(count)
    if G.htmlstyle:
        print("<p class='count'>" + text_to_print(header) + ": ", end="")
    print(get_sum_count(count))
    if G.htmlstyle:
        print("</p>\n")
    else:
        print(": " + text_to_print(header))
    print()


def _print_count_brief(count, header=None, tag1=None, tag2=None):
    count, header = __count_and_header(count)
    cnt = count["counts"]
    if G.htmlstyle and tag1:
        print("<" + tag1 + ">", end="")
    print(str(cnt[CNT_WORDS_TEXT]) + "+" + str(cnt[CNT_WORDS_HEADER]) + "+" + str(cnt[CNT_WORDS_OTHER]), end="")
    for i in range(SIZE_CNT_DEFAULT, G.size_cnt):
        if cnt[i]:
            print("+" + str(cnt[i]) + G.countkey[i], end="")
    print(" (" + str(cnt[CNT_COUNT_HEADER]) + "/" + str(cnt[CNT_COUNT_FLOAT]) +
          "/" + str(cnt[CNT_COUNT_INLINEMATH]) + "/" + str(cnt[CNT_COUNT_DISPLAYMATH]) + ")", end="")
    if G.htmlstyle and tag2:
        print("</" + tag1 + "><" + tag2 + ">", end="")
        tag1 = tag2
    else:
        print(" ", end="")
    print(text_to_print(header), end="")
    if G.htmlstyle and tag1:
        print("</" + tag1 + ">", end="")
    if G.final_line_break:
        print()


def _print_count_details(count, header=None):
    count, header = __count_and_header(count)
    if G.htmlstyle:
        print("<ul class='count'>\n")
    if header:
        formatprint(header + "\n", "li", "header")
    tex = count.get("TeXcode")
    if tex:
        if G.encoding is None:
            formatprint("Encoding: " + tex.get("encoding", "") + "\n", "li")
    if G.sumweights:
        formatprint("Sum count: " + str(get_sum_count(count)) + "\n", "li")
    for i in range(1, G.size_cnt):
        formatprint(G.countdesc[i] + ": " + str(get_count(count, i)) + "\n", "li")
    if get_count(count, CNT_FILE) > 1:
        formatprint(G.countdesc[CNT_FILE] + ": " + str(get_count(count, CNT_FILE)) + "\n", "li")
    subcounts = count.get("subcounts")
    if G.showsubcounts and subcounts and len(subcounts) >= G.showsubcounts:
        formatprint("Subcounts:\n", "li")
        if G.htmlstyle:
            print("<span class='subcount'>\n")
        formatprint("  text+headers+captions (#headers/#floats/#inlines/#displayed)\n", "li", "fielddesc")
        for subcount in subcounts:
            print("  ", end="")
            _print_count_brief(subcount, "li")
        if G.htmlstyle:
            print("</span>\n")
    if G.htmlstyle:
        print("</ul>\n")
    else:
        print()


def _print_count_template(count, header=None, template=None):
    count, header = __count_and_header(count)
    template = template.replace("\\n", "\n")
    if G.htmlstyle:
        template = template.replace("\n", "<br>")
    pattern = re.compile(r"^(.*)\{SUB\?((.*?)\|)?(.*?)(\|(.*?))?\?SUB\}(.*)$", re.I | re.S)
    while True:
        m = pattern.match(template)
        if not m:
            break
        __print_count_using_template(count, m.group(1))
        if number_of_subcounts(count) > 1:
            if m.group(3) is not None:
                print(m.group(3), end="")
            __print_subcounts_using_template(count, m.group(4))
            if m.group(6) is not None:
                print(m.group(6), end="")
        template = m.group(7)
    __print_count_using_template(count, template)


def count_in_template(count, template):
    for key, cnt in G.key2cnt.items():
        template = __process_template(template, key, get_count(count, cnt))
    template = re.sub(r"\{VER\}", re.escape(VERSIONNUMBER), template, flags=re.I)
    template = __process_template(template, "WARN|WARNING|WARNINGS", number_of_distinct_warnings(count))
    template = __process_template(template, "NWARN|NWARNING|NWARNINGS", number_of_warnings(count))
    template = __process_template(template, "ERR|ERROR|ERRORS", count["errorcount"])
    template = __process_template(template, "SUM", get_sum_count(count))
    template = __process_template(template, "TITLE", count.get("title") or "")
    template = __process_template(template, "SUB", number_of_subcounts(count))
    template = re.sub(r"\{([\w\d\+\-\*]+)\}",
                      lambda m: str(__template_expression(m.group(1), count)), template)
    template = re.sub(r"\a", "", template, flags=re.I | re.S)
    return template


def __template_expression(exp, count):
    total = 0
    while True:
        m = re.match(r"^([\+\-]?)((\d+)\*)?(\w+)", exp)
        if not m:
            break
        exp = exp[m.end():]
        cnt = G.key2cnt.get(m.group(4))
        if cnt is not None:
            num = get_count(count, cnt)
            if m.group(1) == "-":
                num = -num
            if m.group(2):
                num *= int(m.group(3))
            total += num
        else:
            print_error("Unknown counter: " + str(m.group(2)))
    return total


def __print_count_using_template(count, template):
    print(count_in_template(count, template))


def __print_subcounts_using_template(count, template):
    subcounts = count.get("subcounts")
    if template and subcounts and len(subcounts) >= G.showsubcounts:
        for subcount in subcounts:
            __print_count_using_template(subcount, template)


def __process_template(template, label, value):
    if value:
        template = re.sub(r"\{(" + label + r")\|([^\|\{\}]+?)\}", r"{\1}", template, flags=re.I | re.S)
        template = re.sub(r"\{(" + label + r")\?(.*?)(\|(.*?))?\?(\1)\}", r"\2", template, flags=re.I | re.S)
    else:
        template = re.sub(r"\{(" + label + r")\|([^\|\{\}]+?)\}", r"\2", template, flags=re.I | re.S)
        template = re.sub(r"\{(" + label + r")\?(.*?)\|(.*?)\?(\1)\}", r"\3", template, flags=re.I | re.S)
        template = re.sub(r"\{(" + label + r")\?(.*?)\?(\1)\}", "", template, flags=re.I | re.S)
    if value is None:
        value = ""
    template = re.sub(r"\{(" + label + r")\}", str(value) + "\a", template, flags=re.I | re.S)
    return template


###### Routines for printing parsing details
def flush_next(tex, style=None):
    ret = None
    if style is not None:
        set_style(tex, style)
    if tex["next"] is not None:
        ret = print_style(tex["next"], tex["style"], tex.get("printstate"))
    tex["printstate"] = None
    tex["style"] = "-"
    return ret


def flush_next_gobble_space(tex, style=None, state=None):
    ret = flush_next(tex, style)
    if ret is None:
        ret = 0
    if state is None:
        state = STATE_IGNORE
    prt = G.printlevel is not None and G.printlevel > 0
    while True:
        m = re.match(r"^([ \t\f]*)(\r\n|\r|\n)([ \t\f]*)", tex["line"])
        if m:
            tex["line"] = tex["line"][m.end():]
            if not prt:
                pass
            elif G.printlevel > 1 or ret:
                print(m.group(1), end="")
                line_return(-1, tex)
                space = m.group(3)
                if G.htmlstyle:
                    space = space.replace("  ", "&nbsp;")
                print(space, end="")
                ret = 0
            else:
                line_return(0, tex)
        else:
            m = re.match(r"^([ \t\f]+)", tex["line"])
            if m:
                tex["line"] = tex["line"][m.end():]
                if prt:
                    print(m.group(1), end="")
        if re.match(r"^\%TC:", tex["line"], re.I):
            return
        m = re.match(r"^(\%+[^\r\n]*)", tex["line"])
        if m:
            tex["line"] = tex["line"][m.end():]
            print_style(m.group(1), "comment")
            ret = 1
        else:
            return


def set_style(tex, style):
    if not (tex["style"] is not None and tex["style"] == "-"):
        tex["style"] = style


def print_style(text, style, state=None):
    if G.printlevel is None or G.printlevel < 0 or text is None or style is None:
        return 0
    colour = G.style.get(style)
    if not colour:
        return
    if colour != "-":
        print_with_style(text, style, colour)
        if state is not None:
            print_style(state, "state")
        if style != "cumsum":
            G.blankline = -1
        return 1
    return 0


def line_return(blank, tex=None):
    if blank < 0 and G.printlevel is not None and G.printlevel < 2:
        blank = 1
    if blank < 0 or blank > G.blankline:
        if tex is not None and G.sumweights:
            num = get_sum_count(tex["subcount"])
            print_style(" [" + str(num) + "]", "cumsum")
        linebreak()
        G.blankline += 1


###### Print help on style/colour codes
STYLE_LIST = ["error", "word", "hword", "oword", "altwd", "ignore", "document",
              "special", "cmd", "exclcmd", "option", "optparm", "envir", "exclenv",
              "specarg", "mathgroup", "exclmath", "math", "mathcmd", "comment",
              "tc", "fileinc", "state", "cumsum"]
STYLE_DESC = {
    "error": "ERROR: TeXcount error message",
    "word": "Text which is counted: counted as text words",
    "hword": "Header and title text: counted as header words",
    "oword": "Caption text and footnotes: counted as caption words",
    "altwd": "Words in user specified counters: counted in separate counters",
    "ignore": "Ignored text or code: excluded or ignored",
    "document": "\\documentclass: document start, beginning of preamble",
    "special": "Special macros, eg require special handling or have side-effects",
    "cmd": "\\macro: macro not counted, but parameters may be",
    "exclcmd": "\\macro: macro in excluded region",
    "option": "[Macro options]: not counted",
    "optparm": "[Optional parameter]: content parsed and styled as counted",
    "specarg": "Special argument, eg with side-effects",
    "envir": "\\begin{name}  \\end{name}: environment",
    "exclenv": "\\begin{name}  \\end{name}: environment in excluded region",
    "mathgroup": "$  $: counted as one equation",
    "exclmath": "$  $: equation in excluded region",
    "math": "2+2=4: maths (inside $...$ etc.)",
    "mathcmd": "$\\macro$: macros inside maths",
    "comment": "% Comments: not counted",
    "tc": "%TC:TeXcount instructions: not counted",
    "fileinc": "File to include: not counted but file may be counted later",
    "state": "[state]: internal TeXcount state",
    "cumsum": "[cumsum]: cumulative sum count"}


def print_style_list():
    if G.printlevel is None or G.printlevel <= 0:
        return
    if G.htmlstyle:
        print('<div class="stylehelp"><p>')
    formatprint("Format/colour codes of verbose output:", "h2")
    print("\n\n")
    for style in STYLE_LIST:
        desc = STYLE_DESC[style]
        m = re.match(r"^(.*):\s+(.*)$", desc)
        if m:
            _help_style_line(m.group(1), style, m.group(2))
        else:
            _help_style_line(desc, style)
    if G.htmlstyle:
        print("</p></div>")
    print("\n\n")


def _help_style_line(text, style, comment=None):
    if comment is None:
        comment = ""
    if G.htmlstyle:
        comment = "&nbsp;&nbsp;....&nbsp;&nbsp;" + text_to_print(comment)
    else:
        comment = " .... " + comment
    if print_style(text, style):
        print(comment, end="")
        linebreak()


###### Option handling
def apply_options():
    apply_encoding_options()
    if G.htmlstyle == HTML_FULL:
        html_head()
    flush_errorbuffer(G.main)
    apply_language_options()
    apply_include_default_packages()
    if G.include_bibliography:
        apply_include_bibliography()
    if G.showcodes > 1 and not G.style.get("<printlevel>"):
        G.style = dict(G.styles["All"])
    if G.showstates:
        set_verbosity_options("+States")
    if not G.sumweights:
        set_verbosity_options("-Sums")
    if G.printlevel is None:
        pl = G.style.get("<printlevel>")
        if pl is None:
            pl = G.default_printlevel
        G.printlevel = pl


def set_verbosity_options(verb):
    if G.default_printlevel < 1:
        G.default_printlevel = 1
    m = re.match(r"^([0-4])", verb) or re.match(r"^=([0-4])?", verb)
    if m:
        key = m.group(1)
        verb = verb[m.end():]
        if key is None:
            G.style = dict(G.styles["<core>"])
        elif key.isdigit() and int(key) in G.styles:
            G.style = dict(G.styles[int(key)])
        else:
            error(G.main, "Unknown verbosity option '" + key + "'.")
            G.style = dict(G.styles["<core>"])
    while True:
        m = re.match(r"^([\+\-]?)(\w+)", verb)
        if not m:
            break
        verb = verb[m.end():]
        add = m.group(1) != "-"
        key = m.group(2)
        st = G.styles.get(key)
        if st:
            if add:
                G.style.update(st)
            else:
                for k in st:
                    G.style.pop(k, None)
        elif key in G.styles.get("All", {}):
            if add:
                G.style[key] = G.styles["All"][key]
            elif G.style.get(key):
                del G.style[key]
        else:
            error(G.main, "Unknown verbosity option '" + key + "'.")
    if verb != "":
        error(G.main, "Unknown verbosity option format: " + verb)


def set_script_options(scriptset, s):
    if not s.startswith("+"):
        del scriptset[:]
    scripts = re.split(r"[+,]", s)
    for scr in scripts:
        scr = scr.replace("_", " ")
        if scr == "Alphabetic":
            warning(G.main, "Using alphabetic instead of Unicode class Alphabetic")
            scr = "alphabetic"
        if re.match(r"^[a-z]", scr):
            scr = "Is_" + scr
        if _is_property_valid(scr):
            scriptset.append(scr)
        else:
            error(G.main, "Unknown script " + scr + " ignored.")


def set_language_option(language):
    if re.match(r"^(count\-?)all$", language):
        G.alphabet_scripts[:] = ["Digit", "Is_alphabetic"]
        G.logogram_scripts[:] = ["Ideographic", "Katakana", "Hiragana", "Thai", "Lao", "Hangul"]
    elif re.match(r"^words(-?only)?$", language):
        del G.logogram_scripts[:]
    elif re.match(r"^(ch|chinese|zhongwen)(-?only)?$", language):
        G.logogram_scripts[:] = ["Han"]
        if language.endswith("-only") or language.endswith("only"):
            G.letter_pattern = None
        G.encoding_guess_order = list(G.named_encoding_guess_order["chinese"])
        return "chinese"
    elif re.match(r"^(jp|japanese)(-?only)?$", language):
        G.logogram_scripts[:] = ["Han", "Hiragana", "Katakana"]
        if "only" in language:
            G.letter_pattern = None
        G.encoding_guess_order = list(G.named_encoding_guess_order["japanese"])
        return "japanese"
    elif re.match(r"^(kr|korean)(-?only)?$", language):
        G.logogram_scripts[:] = ["Han", "Hangul"]
        if "only" in language:
            G.letter_pattern = None
        G.encoding_guess_order = list(G.named_encoding_guess_order["korean"])
        return "korean"
    elif re.match(r"^(kr|korean)-?words?(-?only)?$", language):
        if "only" in language:
            G.alphabet_scripts[:] = ["Hangul"]
            G.logogram_scripts[:] = ["Han"]
        else:
            G.alphabet_scripts[:] = ["Digit", "Is_alphabetic", "Hangul"]
            G.logogram_scripts[:] = ["Han", "Katakana", "Hiragana", "Thai", "Lao"]
        G.encoding_guess_order = list(G.named_encoding_guess_order["korean"])
        return "korean-words"
    elif re.match(r"^(char|character|letter)s?(-?only)?$", language):
        G.word_patterns[:] = ["@"]
        if "only" in language:
            del G.logogram_scripts[:]
        G.countdesc[1] = "Letters in text"
        G.countdesc[2] = "Letters in headers"
        G.countdesc[3] = "Letters in captions"
        return "letter"
    elif re.match(r"^all-nonspace-(char|character|letter)s?$", language):
        G.word_patterns[:] = ["@"]
        G.alphabet_scripts[:] = ["Digit", "Is_alphabetic", "Is_punctuation"]
        G.countdesc[1] = "Characters in text"
        G.countdesc[2] = "Characters in headers"
        G.countdesc[3] = "Characters in captions"
        return "nonspace-characters"
    return None


def apply_encoding_options():
    if G.encoding is not None and G.encoding == "guess":
        G.encoding = None
    if G.encoding is not None:
        try:
            "".encode("ascii").decode(G.encoding)
            if not G.htmlstyle:
                G.output_encoding = G.encoding
        except LookupError:
            error(G.main, "Unknown encoding " + G.encoding + " ignored.")
            G.encoding = None
    if G.output_encoding is None:
        G.output_encoding = "utf8"


def apply_language_options():
    tmp = []
    if G.letter_pattern is not None and G.alphabet_scripts:
        tmp = list(G.alphabet_scripts)
        letterchars = "(?:" + "|".join(_script_class_regex(s) for s in tmp) + ")"
        letter = G.letter_pattern.replace("@", letterchars)
        G.word_patterns = [p.replace("@", letter) for p in G.word_patterns]
    else:
        G.word_patterns = []
    if G.logogram_scripts:
        tmp = list(G.logogram_scripts)
        G.word_patterns.append("(?:" + "|".join(_script_class_regex(s) for s in tmp) + ")")
    if not G.word_patterns:
        error(G.main, "No script (alphabets or logograms) defined. Using fallback mode.")
        G.word_patterns.append(r"\w+")
    G.word_pattern = "|".join(G.word_patterns)


def _script_class_regex(script):
    """Convert a script/property name to a regex character class fragment."""
    if script == "Digit":
        return r"\d"
    if script == "Is_alphabetic":
        return r"[^\W\d_]"
    if script == "Is_alphanumeric":
        return r"[\w]"
    if script == "Is_punctuation":
        return r"[!-/:-@\[-`{-~]"
    if script == "Han":
        return r"[\u4e00-\u9fff\u3400-\u4dbf]"
    if script == "Katakana":
        return r"[\u30a0-\u30ff]"
    if script == "Hiragana":
        return r"[\u3040-\u309f]"
    if script == "Hangul":
        return r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]"
    if script == "Thai":
        return r"[\u0e00-\u0e7f]"
    if script == "Lao":
        return r"[\u0e80-\u0eff]"
    if script == "Ideographic":
        return r"[\u4e00-\u9fff\u3400-\u4dbf]"
    return r"\w"


def apply_include_default_packages():
    dp = G.default_packages.get(G.default_package_option, [])
    for p in dp:
        include_package(p)


def apply_include_bibliography():
    include_package("%incbib")


def tc_macro_param_option(tex, instr, macro, param, option):
    if param is None:
        error(tex, "%TC:" + instr + " requires parameter rule specification.")
        return 0
    elif instr == "macro":
        if not macro.startswith("\\"):
            warning(tex, "%TC:macro " + macro + ": should perhaps be \\" + macro + "?")
        return _tc_macro_set_param(tex, G.texmacro, instr, macro, param)
    elif instr == "exclude":
        warning(tex, "%TC:exclude is deprecated. Use %TC:macro instead.")
        return _tc_macro_set_param(tex, G.texmacro, instr, macro, param)
    elif instr == "header":
        warning(tex, "%TC:header is deprecated. Instead use e.g. %TC:macro \\name [header].")
        G.texmacrocount[macro] = [CNT_COUNT_HEADER]
        return _tc_macro_set_param(tex, G.texmacro, instr, macro, param)
    elif instr == "preambleinclude":
        return _tc_macro_set_param(tex, G.texpreamble, instr, macro, param)
    elif instr == "floatinclude":
        return _tc_macro_set_param(tex, G.texfloatinc, instr, macro, param)
    elif instr in ("group", "envir"):
        if option is None:
            error(tex, "TC:" + instr + " requires contents rule specification.")
            return 0
        opt = key_to_state(option, tex)
        if opt is None:
            return 0
        G.texenvir[macro] = opt
        return _tc_macro_set_param(tex, G.texmacro, instr, PREFIX_ENVIR + macro, param)
    elif instr in ("macrocount", "macroword"):
        return _tc_macro_set_param(tex, G.texmacrocount, instr, macro, param,
                                   key_to_cnt, _REGEX_NUMBER)
    elif instr == "fileinclude":
        param = re.sub(r"^\[(.*)\]$", r"\1", param)
        param = param.replace(",", " ")
        if not re.match(r"^\w+(\s\w+)*$", param):
            assert_(False, tex, "Invalid %TC:fileinclude parameter: " + param)
            return 0
        G.texfileinclude[macro] = param
    elif instr == "breakmacro":
        G.breakpoints[macro] = param
    else:
        error(tex, "Unknown TC command: " + instr)
        return 0
    return 1


def _tc_macro_set_param(tex, hash_, instr, macro, param, keymap=None, validregex=None):
    if keymap is None:
        keymap = key_to_state
        validregex = _REGEX_NUMBER
    param = __interpret_tc_parameter(tex, param, keymap, validregex)
    if param is None:
        return 0
    hash_[macro] = param
    return 1


def __interpret_tc_parameter(tex, param, keymap, validregex):
    if validregex is not None and validregex.match(param):
        return param
    elif re.match(r"^\[([0-9a-zA-Z,:]*)\]$", param):
        params = []
        for key in param[1:-1].split(","):
            value = None
            m = re.match(r"^(\w*):(\w+)$", key)
            if m:
                value = keymap(PREFIX_PARAM_OPTION + m.group(1), tex)
                if value is None:
                    return None
                params.append(value)
                key = m.group(2)
            value = keymap(key, tex)
            if value is None:
                return None
            params.append(value)
        return params
    error(tex, "Invalid TC command parameter: " + param)
    return None


###### File handling
def parse_file_list(files):
    listtotalcount = new_count("Total")
    import glob as globmod
    expanded = []
    for f in files:
        matches = globmod.glob(f)
        expanded.extend(matches if matches else [f])
    for file in expanded:
        filetotalcount = parse_file(file)
        add_to_total(listtotalcount, filetotalcount)
    if G.file_from_stdin:
        filetotalcount = parse_file(_STDIN_)
        add_to_total(listtotalcount, filetotalcount)
    return listtotalcount


def parse_file(file):
    if G.globalworkdir is not None:
        G.workdir = G.globalworkdir
    elif file == _STDIN_:
        G.workdir = ""
    else:
        G.workdir = re.sub(r"^((.*[\\\/])?)[^\\\/]+$", r"\1", file)
    if G.htmlstyle and (G.printlevel > 0 or not G.totalflag):
        print("\n<div class='filegroup'>\n")
    filetotalcount = new_count("File(s) total: " + file)
    G.filelist = []
    _add_file(filetotalcount, [file, G.workdir], "File: " + file)
    for f in G.filelist:
        _add_file(filetotalcount, f, "Included file: " + f[0])
    if not G.totalflag and get_count(filetotalcount, CNT_FILE) > 1:
        print_count(filetotalcount, "sumcount", "Sum of files: " + file)
    if G.htmlstyle and (G.printlevel > 0 or not G.totalflag):
        print("</div>\n\n")
    return filetotalcount


def _add_file(filetotalcount, pathfile, title):
    paths = list(pathfile)
    file = paths.pop(0)
    tex = texfile(file, title)
    if tex is None:
        error(G.main, "File not found or not readable: " + file)
        return
    tex["PATH"] = paths
    parse(tex)
    filecount = next_subcount(tex)
    if not G.totalflag:
        print_count(filecount)
    add_to_total(filetotalcount, filecount)


def include_file(tex, state, file, refparam):
    params = refparam
    type_ = params["<type>"]
    paths = list(tex["PATH"])
    if type_ == "<bbl>" and G.auxdir is not None:
        G.auxdir = re.sub(r"([\\\/])*$", "/", G.auxdir)
        if G.globalworkdir is not None:
            paths = [G.auxdir]
        elif re.match(r"^(\w:)?[\\\/]", G.auxdir):
            paths = [G.auxdir]
        else:
            paths = [G.workdir + G.auxdir]
    for key in type_.split():
        value = params.get(key)
        if key == "dir":
            paths.insert(0, G.workdir + value)
        elif key == "subdir":
            paths.insert(0, paths[0] + value)
    if re.match(r"^(\w:)?[\\\/]", file):
        filepath = file
    else:
        filepath = _find_file_in_path(tex, file, paths, params["SUFFICES"])
        if filepath is None:
            error(tex, "File " + file + " not found in path [" + ";".join(paths) + "].")
            return
    if G.includeTeX == INCLUDE_MERGE:
        bincode = read_binary(filepath)
        if bincode is None:
            error(tex, "File " + filepath + " not readable.")
            return
        flush_next(tex)
        line_return(0, tex)
        texstate = texcode_insert_text(tex, bincode, filepath, paths)
        parse_all(tex, state)
        texcode_restore_state(tex, texstate)
    else:
        G.filelist.append([filepath] + paths)


def _find_file_in_path(tex, file, paths, suffices):
    for suffix in suffices:
        for path in paths:
            if path and not path.endswith(("\\", "/")):
                path += "/"
            filepath = path + file + suffix
            if os.path.isfile(filepath):
                return filepath
    return None


def conditional_print_total(sumcount):
    if G.totalflag or number_of_subcounts(sumcount) > 1:
        if G.totalflag and G.briefsum and G.sumweights:
            print(get_sum_count(sumcount))
        elif G.htmlstyle:
            print("<div class='sumgroup'>\n")
            formatprint("Total word count", "h2")
            print_count(sumcount, "sumcount")
            print("</div>\n")
        else:
            print_count(sumcount, "sumcount")


def option_ansi_colours(flag):
    if flag:
        os.environ.pop("ANSI_COLORS_DISABLED", None)
    else:
        os.environ["ANSI_COLORS_DISABLED"] = "1"


###### Main routines
def main_main(args):
    args = list(G.startup_options) + list(args)
    initialise()

    parser = arg_parser()
    args_for_python = []
    # Convert single dash options to double dash for argparse
    # because that is the python way
    for arg in args:
        if arg.startswith("-") and not arg.startswith("--"):
            args_for_python.append("-"+arg)
        else:
            args_for_python.append(arg)
    options = parser.parse_args(args_for_python)


    check_arguments(options)
    toplevelfiles = parse_arguments(options)
    apply_options()
    if toplevelfiles or G.file_from_stdin:
        if G.show_version and not G.htmlstyle and not (G.briefsum and G.totalflag):
            print("\n=== LaTeX word count (TeXcount version " + VERSIONNUMBER + ") ===\n\n")
        if G.showcodes > 0:
            print_style_list()
        totalcount = parse_file_list(toplevelfiles)
        conditional_print_total(totalcount)
        report_errors()
        if G.option_word_freq or G.option_word_class_freq:
            print_word_freq()
        if G.showcodes < 0:
            print_style_list()
        if G.option_macro_stat:
            print_macro_stat()
    elif G.showcodes > 1:
        print_style_list()
    else:
        error(G.main, "No files specified.")
    close_output()


def initialise():
    _option_subcount()


def check_arguments(options):
    if options.h:
        print_version()
        print_help()
        sys.exit(0)
    elif options.help_man:
        print_version()
        print_help_man()
        sys.exit(0)
    elif options.help_opt_eq is "":
        print_version()
        print_help_options()
        sys.exit(0)
    elif options.help_opt_eq is not None:
        print_version()
        print_help_options_subset(options.help_opt_eq)
        sys.exit(0)
    elif options.help_rule_eq is not None:
        print_version()
        if options.help_rule_eq == "":
            print_help_all_rules()
        else:
            print_help_on_rule(options.help_rule_eq)
        sys.exit(0)
    elif options.help_styles_eq is not None:
        print_version()
        if options.help_styles_eq == "":
            print_help_on_styles()
        else:
            print_help_on_styles(options.help_styles_eq)
        sys.exit(0)
    elif options.help_tcinst:
        print_version()
        print_help_tcinst()
        sys.exit(0)
    elif options.version:
        print_version()
        sys.exit(0)
    elif options.license:
        print_license()
        sys.exit(0)
    return 1



def arg_parser():
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("files", nargs="*", help="Files to process")
    parser.add_argument("--relaxed", action="store_true", help="Uses relaxed rules for word and option handling: i.e. allows more general cases to be counted as either words or macros.")
    parser.add_argument("--restricted", action="store_true", help="Restricts the rules for word and option handling.")
    parser.add_argument("--v", action="store_true", help="Verbose (same as -v3).")
    parser.add_argument("--v0", action="store_true", help="Do not present parsing details.")
    parser.add_argument("--v1", action="store_true", help="Verbose: print parsed words, mark formulae.")
    parser.add_argument("--v2", action="store_true", help="More verbose: also print ignored text.")
    parser.add_argument("--v3", action="store_true", help="Even more verbose: include comments and options.")
    parser.add_argument("--v4", action="store_true", help="Same as -v3 -showstate.")
    parser.add_argument("--v=", dest="v_eq", help="Set verbosity by adding/removing particular types of token (styles) to include in the verbose output. Use -help-style to get details of which tokens are included in each style, and of classes of tokens (style categories).")
    parser.add_argument("--v0=", dest="v0_eq", help="Set verbosity by adding/removing particular types of token (styles) to include in the verbose output. Use -help-style to get details of which tokens are included in each style, and of classes of tokens (style categories).")
    parser.add_argument("--v1=", dest="v1_eq", help="Set verbosity by adding/removing particular types of token (styles) to include in the verbose output. Use -help-style to get details of which tokens are included in each style, and of classes of tokens (style categories).")
    parser.add_argument("--v2=", dest="v2_eq", help="Set verbosity by adding/removing particular types of token (styles) to include in the verbose output. Use -help-style to get details of which tokens are included in each style, and of classes of tokens (style categories).")
    parser.add_argument("--v3=", dest="v3_eq", help="Set verbosity by adding/removing particular types of token (styles) to include in the verbose output. Use -help-style to get details of which tokens are included in each style, and of classes of tokens (style categories).")
    parser.add_argument("--v4=", dest="v4_eq", help="Set verbosity by adding/removing particular types of token (styles) to include in the verbose output. Use -help-style to get details of which tokens are included in each style, and of classes of tokens (style categories).")
    parser.add_argument("--showstates", action="store_true", help="Show internal states (with verbose).")
    parser.add_argument("--brief", action="store_true", help="Only prints a brief, one line summary of counts.")
    parser.add_argument("--quiet","--q",action="store_true", help="Quiet mode, no error messages. Use is discouraged!")
    parser.add_argument("--split",action="store_true", help="Fast output (split) mode")
    parser.add_argument("--strict", action="store_true", help="Strict mode, warns against begin-end groups for which rule are not defined.")
    parser.add_argument("--sum", dest="sum_flag", action="store_true", help="Make sum of all word and equation counts. May also use -sum=#[,#] with up to 7 numbers to indicate how each of the counts (text words, header words, caption words, #headers, #floats, #inlined formulae, #displayed formulae) are summed. The default sum (if only -sum is used) is the same as -sum=1,1,1,0,0,1,1.")
    parser.add_argument("--sum=", dest="sum_eq", help="Make sum of all word and equation counts. May also use -sum=#[,#] with up to 7 numbers to indicate how each of the counts (text words, header words, caption words, #headers, #floats, #inlined formulae, #displayed formulae) are summed. The default sum (if only -sum is used) is the same as -sum=1,1,1,0,0,1,1.")
    parser.add_argument("--nosum", action="store_true", help="Do not compute sum.")
    parser.add_argument("--sub","--subcount", dest="sub_flag", nargs="?", default=None,const="subsection", help="Generate subcounts. Option values are none, part, chapter, section or subsection. Default (-sub) is set to subsection, whereas unset is none. (Alternative option name is -subcount.)")
    parser.add_argument("--nosub", action="store_true", help="Do not generate subcounts.")
    parser.add_argument("--col", action="store_true", help="Use ANSI colours in text output.")
    parser.add_argument("--nc", "--nocol", dest="col",action="store_true", help="No colours (colours require ANSI).")
    parser.add_argument("--nosep", "--noseparator", action="store_true", help="No separating character/string added after each word (default).")
    parser.add_argument("--sep", "--separator",type=str, dest="separator_eq", help="Separating character or string to be added after each word.")
    parser.add_argument("--html", action="store_true", help="Output in HTML format.")
    parser.add_argument("--htmlcore", action="store_true", help="Only HTML body contents.")
    parser.add_argument("--htmlfile", dest="htmlfile", help="HTML template file to use with the -html option. Use <!-- TeXcode --> to indicate where the output from TeXcount should be inserted.")
    parser.add_argument("--tex", action="store_true", help="Encode TeX special characters for output into TeX code")
    parser.add_argument("--cssfile", dest="cssfile",type=Path, help="CSS file to include instead of default styles.")
    parser.add_argument("--css", dest="csshref", type=str,help="CSS href to include instead of default styles. Can use -css=file:{filename} instead of -cssfile={filename}.")
    parser.add_argument("-opt", "--optionfile",type=Path, dest="optionfile_eq", help="Read options/parameters from file.")    
    parser.add_argument("--inc", action="store_true", help="Parse included TeX files (as separate file).")
    parser.add_argument("--merge", action="store_true", help="Merge included TeX files into code (in place).")
    parser.add_argument("--noinc", action="store_true", help="Do not include included tex files (default).")
    parser.add_argument("--incbib", action="store_true", help="Include bibliography in count, include bbl file if needed.")
    parser.add_argument("--nobib", action="store_true", help="Do not include bibliography in count (default).")
    parser.add_argument("--incpackage=", dest="incpackage_eq",type=str, help="Include rules for the given package.")
    parser.add_argument("--total", action="store_true", help="Do not give sums per file, only total sum.")
    parser.add_argument("--0", action="store_true", dest="zero",help="One line output")
    parser.add_argument("--1", action="store_true", dest="one",help="Same as -brief and -total. Ensures there is only one line of output. If used in conjunction with -sum, the output will only be the total number. (NB: Character is the number one, not the letter L.)")
    parser.add_argument("--template=", dest="template_eq", type=str,help="Speficy an output template. Use {1},...,{7}, {SUM} and {TITLE} to include values, {1?...?1} etc. to conditionally include sections, {1?....|...?1} etc. to specify an alternative text if zero. To include subcounts, use {SUB?...?SUB} where ... is replaced with the template to use per subcount. Line shift may be specified using \\n.")
    parser.add_argument("--dir", dest="dir_eq", type=Path,help="Specify the working directory using -dir=path. Remember that the path must end with \\ or /. If only -dir is used, the directory of the provided file is used and paths (e.g. included files) are assumed to be absolute or relative to this. The default at startup is -dir=. which means that the directory from which TeXcount is run is the working directory with all paths absolute or relative to this.")
    parser.add_argument("--auxdir=", dest="auxdir_eq", type=Path,help="Specify directory for  auxilary files, e.g. the bibliograph (.bbl) file. If only -auxdir is used, the working directory (as determined by -dir or -dir=) is assumed. If -auxdir= is used with -dir=, it sets the path to the auxilary directiry. If -auxdir= is used with -dir, the working directory is determined from the location of the provided file, and the path to the auxilary directory is assumed to be absolute or relative to this.")
    parser.add_argument("--enc", "--encoding", type=str,dest="encoding_eq", help="Specify encoding (default is to guess the encoding).")
    parser.add_argument("--utf8", "--unicode", action="store_true", help="Select Unicode (UTF-8) for input and output. This is automatic with -chinese, and is required to handle e.g. Korean text. Note that the TeX file must be save in UTF-8 format (not e.g. GB2312 or Big5), or the result will be unpredictable.")
    parser.add_argument("--alpha", "--alphabets", nargs="+",dest="alphabets_eq", help="List of Unicode character groups (or digit, alphabetic) permitted as letters. Names are separated by ',' or '+'. If list starts with '+', the alphabets will be added to those already included. The default is Digit+alphabetic.")
    parser.add_argument("--logo", "--logograms=", nargs="+",dest="logograms_eq", help="List of Unicode character groups interpreted as whole word characters, e.g. Han for Chinese characters. Names are separated by ',' or '+'. If list starts with '+', the alphabets will be added to those already included. By default, this is set to include Ideographic, Katakana, Hiragana, Thai and Lao.")
    parser.add_argument("--chinese","--ch",  "--zhongwen", action="store_true", help="Turns on support for Chinese characters. TeXcount will then count each Chinese character as a word.")
    parser.add_argument("--japanese","--jp",  action="store_true", help="Turns on support for Japanese characters. TeXcount will count each Japanese character (kanji, hiragana, and katakana) as one word, i.e. not do any form of word segmentation.")
    parser.add_argument( "--korean","--kr", action="store_true", help="Turns on support for Korean. This will count hangul and han characters, i.e. with no word separation. NB: Experimental!")
    parser.add_argument("--kr-words", "--korean-words", action="store_true", help="Turns on support for Korean words, i.e. hangul words separated by characters. Han characters are still counted as characters. NB: Experimental!")
    parser.add_argument("--ch-only", action="store_true", help="As options -chinese, ..., -korean-words, but also excludes letter-based words or trims down the character set to the minimum.")
    parser.add_argument("--char", "--character", "--letters", action="store_true", help="Counts letters/characters instead of words. Note that spaces and punctuation is not counted.")
    parser.add_argument("--char-only", "--character-only", "--letters-only", action="store_true", help="Like -letters, but counts alphabetic letters only.")
    parser.add_argument("--countall", "--count-all", action="store_true", help="The default setting in which all characters are included as either alphabets og logograms.")
    parser.add_argument("--freq", "--freq=", nargs="?",const=1,type=int,dest="freq_eq", help="Produce individual word frequency table. Optionally give minimal number of occurences to be listed.")
    parser.add_argument("--stat", action="store_true", help="Produce statistics on language/script usage.")
    parser.add_argument("--macrostat", "--macrofreq", action="store_true", help="Print macro usage statistics.")
    parser.add_argument("--codes", action="store_true", help="Display output style code overview and explanation. This is on by default.")
    parser.add_argument("--topcodes", action="store_true", help="")
    parser.add_argument("--bottomcodes", action="store_true", help="?")
    parser.add_argument("--nocodes", action="store_true", help="Do not display output style code overview.")
    parser.add_argument("--out", type=Path,dest="out_file", help="Write output to file, give filename as option value.")
    parser.add_argument("--out-stderr", action="store_true", help="Write output to STDERR instead of STDOUT.")
    parser.add_argument("--showver",action="store_true", help="Show version information in output.",default=True)
    parser.add_argument("--nover", action="store_false", dest="showver",help="Do not show version information in output.")
    parser.add_argument("--h", "--?", "--help", action="store_true", help="Help text.")
    parser.add_argument("--h-opt", "--help-opt", "--h-options", "--help-options", dest="help_opt_eq", nargs="?",const="", default=None,help="Help on options, optionally with a subset of options.")
    parser.add_argument("--help-man", "--man", action="store_true", help="Short manual.")
    parser.add_argument("--help-rule", "--help-all-rules", "--h-rules-all", "--help-rules-all",dest="help_rule_eq", nargs="?", const="",default=None,help="Takes a macro or group name as argument and prints the rules for this macro/group.")
    parser.add_argument("--h-styles", "--help-styles", dest="help_styles_eq", nargs="?", const="",default=None,help="Prints all styles and their definitions. Optionally takes a style name as argument and prints the definition for this style.")
    parser.add_argument("--h-tc", "--help-tc", "--h-tcinstructions", "--help-tcinstructions", dest="help_tcinst",action="store_true", help="Prints instructions for TeXcount commands in TeX code.")
    parser.add_argument("--version", action="store_true", help="Print version information.")
    parser.add_argument("--license", "--licence", action="store_true", help="Print license information.")
    return parser





def parse_arguments(options):
    files = options.files
    parse_options_parsing(options)
    parse_options_output(options)
    parse_options_counts(options)
    parse_options_format(options)

    return files


def parse_options_preset(arg):
    # TODO fix preset file loading
    m = re.match(r"^-(opt|option|options|optionfile)=(.*)$", arg)
    if m:
        _parse_optionfile(m.group(2))
        return True
    return False


def parse_options_parsing(options):
    G.file_from_stdin = 0
    if options.merge:
        G.includeTeX = INCLUDE_MERGE
    elif options.inc:
        G.includeTeX = INCLUDE_AFTER
    else:
        G.includeTeX = INCLUDE_NONE
    if options.incpackage_eq:
        include_package(options.incpackage_eq)
    if options.incbib:
        G.include_bibliography = 1
    if options.dir_eq is not None:
        G.globalworkdir = options.dir_eq
        G.globalworkdir = re.sub(r"([^/\\])$", r"\1/", G.globalworkdir)
    if options.auxdir_eq is not None:
        G.auxdir = options.auxdir_eq
        G.auxdir = re.sub(r"([^/\\])$", r"\1/", G.auxdir)
    if options.encoding_eq is not None:
        G.encoding = options.encoding_eq
    else:
        G.encoding = "utf8"
    if options.alphabets_eq is not None:
        set_script_options(G.alphabet_scripts, options.alphabets_eq)
    if options.logograms_eq is not None:
        set_script_options(G.logogram_scripts, options.logograms_eq)
    if options.chinese:
        G.logogram_scripts[:] = ["Han"]
        G.encoding_guess_order = list(G.named_encoding_guess_order["chinese"])
    if options.japanese:
        G.logogram_scripts[:]= ["Han", "Hiragana", "Katakana"]
        G.encoding_guess_order = list(G.named_encoding_guess_order["japanese"])
    if options.korean:
        G.logogram_scripts[:] = ["Han", "Hangul"]
        G.encoding_guess_order = list(G.named_encoding_guess_order["korean"])
    if options.countall:
        G.alphabet_scripts[:] = ["Digit", "Is_alphabetic"]
        G.logogram_scripts[:] = ["Ideographic", "Katakana", "Hiragana", "Thai", "Lao", "Hangul"]
    if options.relaxed:
        G.macro_option_pattern = r"\[\n?([^\[\]\n]\n?)*\]"
        G.letter_pattern = G.named_letter["relaxed"]
    if options.restricted:
        G.macro_option_pattern = r"\[(\w|[,\-\s\~\.\:\;\+\?\*\_\=])*\]"
        G.letter_pattern = "@"

    






def parse_options_counts(options):
    if options.sum_eq is not None:
        _option_sum(options.sum_eq)
    if options.nosum:
        G.sumweights = []
    if options.sub_flag is not None:
        _option_subcount(options.sub_flag)
        #elif re.match(r"^-(nosub|nosubcounts?)", arg):
        #    G.showsubcounts = 0
        if options.freq_eq is not None:
            G.option_word_freq = options.freq_eq
        if options.stat:
            G.option_word_class_freq = 1
        if options.macrostat:
            G.option_macro_stat = 1


def _option_sum(arg):
    if arg is None:
        G.sumweights = [0, 1, 1, 1, 0, 0, 1, 1]
    elif re.match(r"^(\d+(\.\d*)?([,+]\d+(\.\d*)?){0,6})$", arg):
        G.sumweights = [0] + [float(x) for x in re.split(r"[,+]", arg)]
        sys.stderr.write("SUMWEIGHTS: " + ", ".join(map(str, G.sumweights)) + "\n")
    else:
        sys.stderr.write("Warning: Option value " + str(arg) + " not valid, ignoring option.\n")


def _option_subcount(arg=None):
    G.showsubcounts = 2
    if arg is None:
        G.breakpoints = dict(G.breakpoints_options["default"])
    elif arg in G.breakpoints_options:
        G.breakpoints = dict(G.breakpoints_options[arg])
    else:
        sys.stderr.write("Warning: Option value " + str(arg) + " not valid, using default instead.\n")
        G.breakpoints = dict(G.breakpoints_options["default"])


def parse_options_output(options):
    if options.strict:
        G.strictness = 1
    if options.v or options.v3:
        set_verbosity_options("3")
    if options.v0:
        set_verbosity_options("0")
    elif options.v1:
        set_verbosity_options("1")
    elif options.v2:
        set_verbosity_options("2")
    elif options.v4:
        set_verbosity_options("4")

    if options.showstates:
            G.showstates = 1
    if options.quiet:
            G.printlevel = -1
    if options.template_eq is not None:
        _set_output_template(options.template_eq)
    if options.split:
        G.option_fast = 1
    else:
        G.option_fast = 0

    if options.showver:
        G.show_version = 1
    elif options.nover:
        G.show_version = -1
    if options.separator_eq is not None:
        G.separator = options.separator_eq
    if options.out_file is not None:
        sys.stdout = open(options.out_file, "w", encoding="utf-8")
    elif options.out_stderr:
        sys.stdout = sys.stderr


def _set_output_template(template):
    G.outputtemplate = template
    if re.search(r"\{(SUM)[?\}]", template, re.I) and not G.sumweights:
        G.sumweights = [0, 1, 1, 1, 0, 0, 1, 1]
    if re.search(r"\{SUB\?", template, re.I) and not G.showsubcounts:
        _option_subcount()


def parse_options_format(options):
    if options.brief:
        G.briefsum = 1
    if options.total:
        G.totalflag = 1
    if options.zero:
        G.briefsum = 1
        G.totalflag = 1
        G.printlevel = -1
        G.final_line_break = 0
    if options.one:
        G.briefsum = 1
        G.totalflag = 1
        G.printlevel = -1
    if options.htmlcore:
        option_ansi_colours(0)
        G.htmlstyle = HTML_CORE
    if options.html:
        option_ansi_colours(0)
        G.htmlstyle = HTML_FULL
    if options.tex:
        option_ansi_colours(0)
        G.texcodeoutput = 1
    if options.col:
        option_ansi_colours(1)
    else:
        option_ansi_colours(0)
    if options.codes:
        G.showcodes = 2
    if options.topcodes:
        G.showcodes = 1
    elif options.bottomcodes:
        G.showcodes = -1
    elif options.nocodes:
        G.showcodes = 0
    if options.htmlfile is not None:
        G.htmlfile = options.htmlfile
    if options.cssfile is not None:
        G.cssfile = options.cssfile
    if options.csshref is not None:
        G.csshref = options.csshref


def _parse_optionfile(filename):
    try:
        with open(filename, encoding="utf-8") as fh:
            options = fh.readlines()
    except OSError:
        raise SystemExit("Option file not found: " + filename + "\n")
    options = [re.sub(r"^\s*(#.*|)", "", o) for o in options]
    text = "".join(options)
    text = re.sub(r"(\n|\r|\r\n)\s*\\", "", text)
    for arg in text.split("\n"):
        if not __optionfile_tc(arg) and not parse_option(arg):
            raise SystemExit("Invalid option " + arg + " in " + filename + ".\n")


def __optionfile_tc(arg):
    return False


###### HTML routines
def html_head():
    if G.htmlfile is not None:
        try:
            with open(G.htmlfile, encoding="utf-8") as fh:
                text = fh.read()
            m = (re.search(r"^(.*)<!--+\s*texcount\s*--+>(.*)$", text, re.I | re.S)
                 or re.search(r"^(.*)\$\{texcount\}(.*)$", text, re.I | re.S)
                 or re.search(r"^(.*)(<\/body.*)$", text, re.I | re.S))
            if m:
                G.htmlopen = m.group(1)
                G.htmlclose = m.group(2)
            else:
                error(G.main, "Invalid HTML template format.")
        except OSError:
            error(G.main, "HTML template file not found: " + G.htmlfile)
    if G.htmlopen is not None:
        htmlopen = G.htmlopen.replace("${encoding}", G.output_encoding or "")
        htmlopen = htmlopen.replace("${version}", _html_version())
        print(htmlopen, end="")
        G.htmlopen = None
    else:
        print("<html>\n<head>\n")
        print("<meta http-equiv='content-type' content='text/html; charset=" + (G.output_encoding or "") + "'>\n")
        _print_html_style()
        for line in G.htmlhead:
            print(line)
        print("</head>\n\n<body>\n")
        print("\n<h1>LaTeX word count", end="")
        if G.show_version > 0:
            print(" (version " + _html_version() + ")", end="")
        print("</h1>\n")


def html_tail():
    if G.htmlclose is not None:
        print(G.htmlclose, end="")
        G.htmlclose = None
    else:
        print("</body>\n\n</html>\n")


def _html_version():
    return re.sub(r"\b(alpha|beta)\b", r"&\1;", VERSIONNUMBER)


def _print_html_style():
    if G.csshref is not None:
        print("<link rel='stylesheet' href='" + G.csshref + "' type='text/css'>\n")
        return
    if G.cssfile is not None:
        try:
            with open(G.cssfile, encoding="utf-8") as fh:
                print("<style>\n<!---\n" + fh.read() + "-->\n</style>\n")
            return
        except OSError:
            error(G.main, "CSS file not found: " + G.cssfile)
    print("""<style>
<!--
body {width:auto;padding:5;margin:5;}
.error {font-weight:bold;color:#f00;font-style:italic; border: solid 1px red;}
.word,.hword,.oword,.altwd {border-left: 1px solid #CDF; border-bottom: 1px solid #CDF;}
.word {color: #009}
.hword {color: #009; font-weight: 700;}
.oword {color: #009; font-style: italic;}
.altwd {color: #c0c; font-style: oblique;}
.cmd {color: #c00;}
.exclcmd {color: #f99;}
.option {color: #cc0;}
.optparm {color: #c90;}
.envir, .document {color: #900; font-weight:bold;}
.math {color: #6c0;}
.mathgroup {color: #090;}
.exclmath {color: #9f6;}
.mathcmd {color: #6c0;}
.ignore {color: #999;}
.exclenv {color:#c66;}
.special {color:#c66; font-weight: bold;}
.specarg {color:#c66; font-weight: bold; font-style: italic;}
.tc {color: #999; font-weight:bold;}
.comment {color: #999; font-style: italic;}
.state {color: #990; font-size: 70%;}
.cumsum {color: #999; font-size: 80%;}
.fileinc {color: #696; font-weight:bold;}
.warning {color: #c00; font-weight: 700;}
.note {color: #c90; font-weight: bold;}

div.filegroup, div.parse, div.stylehelp, div.count, div.sumcount, div.error {
   border: solid 1px #999; margin: 4pt 0pt; padding: 4pt;
}
div.stylehelp {font-size: 80%; background: #fffff0; margin-bottom: 16pt;}
div.filegroup {background: #dfd; margin-bottom: 16pt;}
div.count {background: #ffe;}
div.sumcount {background: #cec;}
div.error {background: #fcc;}
.parse {font-size: 80%; background: #f8fff8; border-bottom:none;}

ul.count {list-style-type: none; margin: 4pt 0pt; padding: 0pt;}
.count li.header {font-weight: bold; font-style: italic;}
.subcount li.header {font-weight: normal; font-style: italic;}
.subcount li {margin-left: 16pt; font-size: 80%;}
.fielddesc {font-style: italic;}
.nb {color: #900;}

table.stat {border:2px solid #339; margin:0 0 8pt 0; background:#666; border-collapse:collapse;}
table.stat tr {border:1px solid #CCC;}
table.stat th, table.stat td {padding:1pt 4pt;}
table.stat col {padding:4pt;}
table.stat thead {background: #CCF;}
table.stat tbody {border:1px solid #333;}
table.stat tbody.sumstat {background:#FFC;}
table.stat tbody.langstat {background:#FEE;}
table.stat tbody.wordstat {background:#EEF;}
table.stat tbody.macrostat {background:#EFE;}
table.stat .sum {font-weight:bold; font-style:italic;}
-->
</style>""")


###### Text data (from __DATA__ section of the Perl script)
STRINGDATA = {}


def _load_stringdata():
    global STRINGDATA
    if STRINGDATA:
        return
    data = _RAW_DATA
    data = re.sub(r"\$\{(\w+)\}", lambda m: str(GLOBALDATA.get(m.group(1), "[[" + m.group(1) + "]]")), data)
    lines = data.split("\n")
    current = None
    result = {}
    for line in lines:
        m = re.match(r"^:{3,}\s*(\w+)?$", line)
        if m:
            current = m.group(1)
            if current is not None:
                result[current] = []
        elif current is not None:
            result[current].append(line.rstrip("\r"))
    STRINGDATA = result


def stringdata(name):
    _load_stringdata()
    return STRINGDATA.get(name)


def stringdatum(name):
    data = stringdata(name)
    return data[-1] if data else None


GLOBALDATA = {
    "versionnumber": VERSIONNUMBER,
    "versiondate": VERSIONDATE,
    "maintainer": "Einar Andreas Rodland",
    "copyrightyears": "2008-2020",
    "website": "https://app.uio.no/ifi/texcount/",
}


def wprintstringdata(name, *args):
    data = stringdata(name)
    if data is None:
        error(G.main, "No StringData " + name + ".", "BUG")
        return
    wprintlines(*args, *data)


def wprint(text):
    lines = text.split("\n")
    wprintlines(*lines)


def wprintlines(*lines):
    ind1 = 2
    ind2 = 6
    for line in lines:
        if line.startswith("@"):
            line = " " + line[1:]
            ind1 = line.find("-")
            ind2 = line.find(":")
            if ind1 < 1:
                ind1 = ind2
            continue
        firstindent = 0
        m = re.match(r"^(\t|\s{2,})(\S)", line)
        if m:
            line = m.group(2) + line[m.end():]
            firstindent = ind1
        indent = firstindent
        m = re.match(r"^(.*?\S)(\t|\s{2,})(.*)$", line)
        if m:
            indent = ind2
            if m.group(1) == "|":
                line = " "
            else:
                line = m.group(1) + "   "
            i = indent - firstindent - len(line)
            if i > 0:
                line += " " * i
            line += m.group(3)
        print(textwrap.fill(line, TERMINALWIDTH,
                            initial_indent=" " * firstindent,
                            subsequent_indent=" " * indent))


def print_version():
    wprintstringdata("Version")


def print_license():
    wprintstringdata("License")


def print_help():
    wprintstringdata("ShortHelp")


def print_help_man():
    wprintstringdata("HelpTitle")
    wprintstringdata("HelpText")
    wprintstringdata("Reference")


def print_help_tcinst():
    wprintstringdata("TCinstructions")


def print_help_options():
    wprintstringdata("OptionsHead")
    wprintstringdata("Options", stringdatum("OptionsFormat"))


def print_help_options_subset(pattern):
    data = stringdata("Options")
    if data is None:
        error(G.main, "No StringData Options.", "BUG")
        return
    options = []
    for line in data:
        if re.search(r"^\s*([^\s]+\s)*[^\s]*" + re.escape(pattern), line):
            options.append(line)
    if not options:
        print("No options contained " + pattern + ".")
    else:
        print("Options containing \"" + pattern + "\":\n\n")
        wprintlines(stringdatum("OptionsFormat"), *options)


def print_help_all_rules(subset=None):
    print("### Overview of TeXcount rules (except some hardcoded rules)")
    _print_all_rules(G.texpackageinc, G.texpreamble, G.texfloatinc, G.texmacro,
                     G.texenvir, G.texmacrocount)
    packages = {}
    __aggregate_package_rules(packages, 0, G.package_texpackageinc)
    __aggregate_package_rules(packages, 1, G.package_texpreamble)
    __aggregate_package_rules(packages, 2, G.package_texfloatinc)
    __aggregate_package_rules(packages, 3, G.package_texmacro)
    __aggregate_package_rules(packages, 4, G.package_texenvir)
    __aggregate_package_rules(packages, 5, G.package_texmacrocount)
    __aggregate_package_rules(packages, 6, G.package_subpackage)
    for pck in sorted(packages):
        if pck in G.package_subpackage:
            print("## Package: " + pck + " (includes: " + ",".join(G.package_subpackage[pck]) + ")")
        else:
            print("## Package: " + pck)
        rules = packages[pck]
        rules += [{}] * (6 - len(rules))
        rules = rules[:6]
        _print_all_rules(*(rules + [{}] * (6 - len(rules))))
    print("### Done!\n")


def __aggregate_package_rules(packages, index, hash_):
    for pck in hash_:
        if pck not in packages:
            packages[pck] = []
        while len(packages[pck]) <= index:
            packages[pck].append({})
        packages[pck][index] = hash_[pck]


def _print_all_rules(packageinc, preamble, floatinc, macro, envir, macrocount):
    __print_rules("Include package", packageinc, G.state2key)
    __print_rules("Preamble macros", preamble, G.state2key)
    __print_rules("Float included macros", floatinc, G.state2key)
    __print_rules("Macros", macro, G.state2key)
    __print_rules("Environment content (see begin{envir} for arguments)", envir, G.state2key)
    __print_rules("Macrocount", macrocount, G.state2key)


def __print_rules(title, hash_, *translations):
    if not hash_:
        return
    print("# " + title)
    for key in sorted(hash_):
        print(key + " " + _to_string(hash_[key], *translations))


def _to_string(x, tr=None, *trs):
    if tr is None:
        tr = {}
        try:
            if x in tr:
                return tr[x]
        except TypeError:
            print("ERROR: unhashable:",x)
#            sdfsf
        strs = []
        for item in x:
            strs.append(_to_string(item, *(trs or ({}))))
        return "(" + ",".join(strs) + ")"
    else:
        return str(x)


def print_help_on_rule(arg):
    rules = {
        "\\documentclass": "Initiates LaTeX document preamble.",
        "\\begin": "Treatmend depends on environment handling rules.",
        "\\def": "Excluded from count.",
        "\\verb": "Strong exclude for enclosed region.",
        "$": "Opens or closes inlined equation",
        "$$": "Opens or closes displayed equation.",
        "\\(": "Opens inlined equation.",
        "\\)": "Closes inlined equation initiated by \\(.",
        "\\[": "Opens displayed equation.",
        "\\]": "Closes displayed equation initiated by \\[.",
    }
    if arg is None or arg.strip() == "":
        print("\nSpecify macro or environment name after the -h= option.\n")
        return
    if re.match(r"^[\w\-\%]+:", arg):
        remove_all_rules()
        rules = {}
        while True:
            m = re.match(r"^([\w\-\%]+):", arg)
            if not m:
                break
            include_package(m.group(1))
            arg = arg[m.end():]
    if arg in rules:
        print("\nSpecial rule (hard coded) for " + arg)
        print(rules[arg])
    elif arg.startswith("\\"):
        hasrule = 0
        print("\nRule(s) for macro " + arg)
        if arg in G.texmacrocount:
            hasrule = 1
        if arg in G.texfileinclude:
            hasrule = 1
            print("Takes file name as parameter which is included in document.")
        if arg in G.texmacro:
            hasrule = 1
            _print_rule_macro(arg, G.texmacro[arg])
        if arg in G.texfloatinc:
            hasrule = 1
            print("\nIncluded inside floats:")
            _print_rule_macro(arg, G.texfloatinc[arg])
        if not hasrule:
            print("\nNo macro rule defined for " + arg + ".\nParameters treated as surrounding text.")
    else:
        if arg in G.texenvir:
            print("\nRule for environment " + arg)
            _print_rule_macrocount(PREFIX_ENVIR + arg)
            _print_rule_envir(arg, G.texenvir[arg])
        else:
            print("\nNo default environment rule defined for " + arg + ".\nContent handled as surrounding text.")


def _print_rule_macro(arg, def_):
    if def_ is None:
        print("Takes no parameter(s).")
    elif isinstance(def_, list):
        optionflag = 0
        print("Takes has the following parameters and parameter rules:")
        for state in def_:
            if state == _STATE_OPTION:
                optionflag = 1
            elif state == _STATE_NOOPTION:
                print(" - no [] options permitted here")
            elif state == _STATE_AUTOOPTION:
                pass
            elif optionflag:
                optionflag = 0
                print(" + optional [] containing " + str(state))
            else:
                print(" + " + str(state))
    else:
        print("Takes " + str(def_) + " parameter(s): content ignored, i.e. not included in counts.")


def _print_rule_envir(arg, def_):
    print("Contents parsed as " + str(def_))
    if PREFIX_ENVIR + arg in G.texmacro:
        _print_rule_macro(arg, G.texmacro[PREFIX_ENVIR + arg])
    else:
        print("Takes no parameter(s).")


def _print_rule_macrocount(arg):
    def_ = G.texmacrocount.get(arg)
    if def_ is None:
        return None
    if isinstance(def_, list):
        wd = [G.countdesc[c] if c < len(G.countdesc) else str(c) for c in def_]
        print("Increments the following counters: " + "; ".join(wd) + ".")
    else:
        print("Counted as " + str(def_) + " word(s).")


def print_help_on_styles(style=None):
    if style is not None:
        if style in G.styles:
            _print_help_on_style_category(style)
            keys = sorted(k for k in G.styles[style] if re.match(r"^\w+$", k))
            print(textwrap.fill(style + " = " + ", ".join(keys) + ".",
                                TERMINALWIDTH, initial_indent="", subsequent_indent="    "))
        elif style in STYLE_DESC:
            print(style + " = " + STYLE_DESC[style])
        else:
            print("Unknown style or style category: " + style + ".")
    else:
        print(textwrap.fill("Styles: " + ", ".join(STYLE_LIST) + ".",
                            TERMINALWIDTH, initial_indent="", subsequent_indent="   "))
        print()
        cats = sorted(k for k in G.styles if re.match(r"^\w+$", k))
        print(textwrap.fill("Style categories: " + ", ".join(cats) + ".",
                            TERMINALWIDTH, initial_indent="", subsequent_indent="   "))
        print()
        print("Use -help-style={style} to get help on particular style or style category.")


def _print_help_on_style_category(cat, prefix=None, indent=None):
    pass


###### Raw text data (mirrors the __DATA__ section)
_RAW_DATA = r"""
::::::::::::::::::::::::::::::::::::::::
:::::::::: Version
TeXcount version ${versionnumber}, ${versiondate}.

:::::::::: Reference
Go to the TeXcount web page
    ${website}
for more help and information about the script: news, updates, help, usage tips, known issues and short-comings, or to access the script as a web application. Feedback such as problems or errors can be reported to einarro@ifi.uio.no.

The TeXcount script is copyright of ${maintainer} (${copyrightyears}) and published under the LaTeX Project Public Licence.

:::::::::: License
TeXcount version ${versionnumber}
  
Copyright ${copyrightyears} ${maintainer}

The TeXcount script is published under the LaTeX Project Public License (LPPL)
    https://www.latex-project.org/lppl.txt
which grants you, the user, the right to use, modify and distribute the script. However, if the script is modified, you must change its name or use other technical means to avoid confusion.

The script has LPPL status "maintained" with ${maintainer} being the current maintainer.

::::::::::::::::::::::::::::::::::::::::
:::::::::: ShortHelp
Syntax: texcount.py [options] files

Use option -help (or just -h) to get help. For more detailed help, the following alternatives exist:
@ -                      :
  -help-man, -man          Manual with more extensive help
  -help-rule={macro/envir}    Macro/environment handling rule (backslash needed with macros)       
  -help-options (-hopt)    Get list of command line options
  -help-options={substring}    Help on options containing substring
  -help-styles             List styles which determine how different elements (words, macros, etc) are presented in the verbose output
  -help-style={style}      Describe a particular style or style category
  -help-tc, -help-instructions    Help on %TC:instruction for inserting TeXcount instructions into the TeX code.

Help, documentation, FAQ and updates are available from the TeXcount web page:
    ${website}
or through running
    texdoc texcount
on the command line.

::::::::::::::::::::::::::::::::::::::::
:::::::::: HelpTitle
***************************************************************
*   TeXcount version ${versionnumber}, ${versiondate}
*

Count words in TeX and LaTeX files, ignoring macros, tables, formulae, etc.

::::::::::::::::::::::::::::::::::::::::
:::::::::: HelpText
The script counts words as either words in the text, words in headers/titles or words in floats (figure/table captions). Macro options (i.e. \\macro[...]) are ignored; macro parameters (i.e. \\macro{...}) are counted or ignored depending on the macro, but by default counted. Begin-end groups are by default ignored and treated as 'floats', though some (e.g. center) are counted.

Mathematical formulae are not counted as words, but are instead counted separately with separate counts for inlined formulae and displayed formulae. Similarly, the number of headers and the number of 'floats' are counted. Note that 'float' is used here to describe anything defined in a begin-end group unless explicitly recognized as text or mathematics.

The verbose options (-v1, -v2, -v3, showstate) produces output indicating how the text has been interpreted. Check this to ensure that words in the text has been interpreted as such, whereas mathematical formulae and text/non-text in begin-end groups have been correctly interpreted.

Summary, as well as the verbose output, may be produced as text (default) or as HTML code using the -html option. The HTML may then be sent to file which may be viewed with you favourite browser.

Under UNIX, unless -nocol (or -nc) has been specified, the output will be colour coded using ANSI colour codes. Counted text is coloured blue with headers are in bold and in HTML output caption text is italicised. Use 'less -r' instead of just 'less' to view output: the '-r' option makes less treat text formating codes properly. Windows does not support ANSI colour codes, and so this is turned off by default.

::::::::::::::::::::::::::::::::::::::::
:::::::::: OptionsHead

Syntax: texcount.py [options] files

Options:

:::::::::: OptionsFormat
@ -          :
:::::::::: Options
  -relaxed      Uses relaxed rules for word and option handling: i.e. allows more general cases to be counted as either words or macros.
  -restricted    Restricts the rules for word and option handling.
  -v            Verbose (same as -v3).
  -v0           Do not present parsing details.
  -v1           Verbose: print parsed words, mark formulae.
  -v2           More verbose: also print ignored text.
  -v3           Even more verbose: include comments and options.
  -v4           Same as -v3 -showstate.
  -v=, v0=, ..., -v4=    Set verbosity by adding/removing particular types of token (styles) to include in the verbose output. Use -help-style to get details of which tokens are included in each style, and of classes of tokens (style categories).
  -showstate    Show internal states (with verbose).
  -brief        Only prints a brief, one line summary of counts.
  -q, -quiet    Quiet mode, no error messages. Use is discouraged!
  -strict       Strict mode, warns against begin-end groups for which rule are not defined.
  -sum, -sum=   Make sum of all word and equation counts. May also use -sum=#[,#] with up to 7 numbers to indicate how each of the counts (text words, header words, caption words, #headers, #floats, #inlined formulae, #displayed formulae) are summed. The default sum (if only -sum is used) is the same as -sum=1,1,1,0,0,1,1.
  -nosum        Do not compute sum.
  -sub, -sub=   Generate subcounts. Option values are none, part, chapter, section or subsection. Default (-sub) is set to subsection, whereas unset is none. (Alternative option name is -subcount.)
  -nosub        Do not generate subcounts.
  -col          Use ANSI colours in text output.
  -nc, -nocol   No colours (colours require ANSI).
  -nosep, -noseparator   No separating character/string added after each word (default).
  -sep=, -separator=   Separating character or string to be added after each word.
  -html         Output in HTML format.
  -htmlcore     Only HTML body contents.
  -htmlfile=    HTML template file to use with the -html option. Use <!-- TeXcode --> to indicate where the output from TeXcount should be inserted.
  -tex          Encode TeX special characters for output into TeX code
  -cssfile=     CSS file to include instead of default styles.
  -css=         CSS href to include instead of default styles. Can use -css=file:{filename} instead of -cssfile={filename}.
  -opt=, -optionfile=   Read options/parameters from file.
  -             Read LaTeX code from STDIN.
  -inc          Parse included TeX files (as separate file).
  -merge        Merge included TeX files into code (in place).
  -noinc        Do not include included tex files (default).
  -incbib       Include bibliography in count, include bbl file if needed.
  -nobib        Do not include bibliography in count (default).
  -incpackage=    Include rules for the given package.
  -total        Do not give sums per file, only total sum.
  -1            Same as -brief and -total. Ensures there is only one line of output. If used in conjunction with -sum, the output will only be the total number. (NB: Character is the number one, not the letter L.)
  -template=    Speficy an output template. Use {1},...,{7}, {SUM} and {TITLE} to include values, {1?...?1} etc. to conditionally include sections, {1?....|...?1} etc. to specify an alternative text if zero. To include subcounts, use {SUB?...?SUB} where ... is replaced with the template to use per subcount. Line shift may be specified using \\n.
  -dir, -dir=   Specify the working directory using -dir=path. Remember that the path must end with \\ or /. If only -dir is used, the directory of the provided file is used and paths (e.g. included files) are assumed to be absolute or relative to this. The default at startup is -dir=. which means that the directory from which TeXcount is run is the working directory with all paths absolute or relative to this.
  -auxdir, -auxdir=   Specify directory for auxilary files, e.g. the bibliograph (.bbl) file. If only -auxdir is used, the working directory (as determined by -dir or -dir=) is assumed. If -auxdir= is used with -dir=, it sets the path to the auxilary directiry. If -auxdir= is used with -dir, the working directory is determined from the location of the provided file, and the path to the auxilary directory is assumed to be absolute or relative to this.
  -enc=, -encoding=    Specify encoding (default is to guess the encoding).
  -utf8, -unicode    Selects Unicode (UTF-8) for input and output. This is automatic with -chinese, and is required to handle e.g. Korean text. Note that the TeX file must be save in UTF-8 format (not e.g. GB2312 or Big5), or the result will be unpredictable.
  -alpha=, -alphabets=    List of Unicode character groups (or digit, alphabetic) permitted as letters. Names are separated by ',' or '+'. If list starts with '+', the alphabets will be added to those already included. The default is Digit+alphabetic.
  -logo=, -logograms=    List of Unicode character groups interpreted as whole word characters, e.g. Han for Chinese characters. Names are separated by ',' or '+'. If list starts with '+', the alphabets will be added to those already included. By default, this is set to include Ideographic, Katakana, Hiragana, Thai and Lao.
  -ch, -chinese, -zhongwen    Turns on support for Chinese characters. TeXcount will then count each Chinese character as a word.
  -jp, -japanese    Turns on support for Japanese characters. TeXcount will count each Japanese character (kanji, hiragana, and katakana) as one word, i.e. not do any form of word segmentation.
  -kr, -korean    Turns on support for Korean. This will count hangul and han characters, i.e. with no word separation. NB: Experimental!
  -kr-words, -korean-words    Turns on support for Korean words, i.e. hangul words separated by characters. Han characters are still counted as characters. NB: Experimental!
  -ch-only, ..., -korean-words-only    As options -chinese, ..., -korean-words, but also excludes letter-based words or trims down the character set to the minimum.
  -char, -character, -letters    Counts letters/characters instead of words. Note that spaces and punctuation is not counted.
  -char-only, ..., -letters-only    Like -letters, but counts alphabetic letters only.
  -countall, -count-all    The default setting in which all characters are included as either alphabets og logograms.
  -freq, -freq=    Produce individual word frequency table. Optionally give minimal number of occurences to be listed.
  -stat         Produce statistics on language/script usage.
  -macrostat, -macrofreq    Print macro usage statistics.
  -codes        Display output style code overview and explanation. This is on by default.
  -nocodes      Do not display output style code overview.
  -out=         Write output to file, give filename as option value.
  -out-stderr   Write output to STDERR instead of STDOUT.
  -h, -?, -help, /?    Help text.
  -help-man, -man    Short manual.
  -h=, -help-rule=    Takes a macro or group name as option and returns a description of the rules for handling this if any are defined. If handling rule is package specific, use -incpackage=package name: -incpackage must come before -h= on the command line to take effect.
  -help-options, -h-opt    List all options.
  -help-options=, -h-opt=   List all options containing the provided string, e.g. -h-opt=dir or -h-opt=-v (the initial - in -v causes only options starting with v to be listed).
  -help-tc, -help-inst    List all TeXcount instructions insertable as %TC comments in the TeX document.
  -help-style   List the styles and style categories: i.e. those permitted used with -v={styles-list}.
  -help-style=   Give description of style or style category.
  -ver, -version    Print version number.
  -lic, -license, -licence    Licence information.

::::::::::::::::::::::::::::::::::::::::
:::::::::: TCinstructions
Parsing instructions may be passed to TeXcount using comments in the LaTeX files on the format
@ -      :
  %TC:instruction arguments
and are used to control how TeXcount parses the document. The following instructions are used to set parsing rules which will apply to all subsequent parsing (including other files):
  %TC:macro [macro] [param.states]
    |    macro handling rule, no. of and rules for parameters
  %TC:macrocount [macro] [number]
    |    macro counted as a given number of words (alternative: %TC:macroword)
  %TC:header [macro] [param.states]
    |    header macro rule, as macro but counts as one header (deprecated, use instead: %TC:macro \macro [header])
  %TC:breakmacro [macro] [label]
    |    macro causing subcount break point
  %TC:envir [name] [param.states] [content-state]
    |    \begin-\end environment handling rule (alternative: %TC:group)
  %TC:floatinclude [macro] [param.states]
    |    as macro, but also counted inside floats
  %TC:preambleinclude [macro] [param.states]
    |    as macro, but also counted inside the preamble
  %TC:fileinclue [macro] [rule]
    |    file include, add .tex if rule=2, not if rule=0, if missing when rule=1
The [param.states] is used to indicate the number of parameters used by the macro and the rules of handling each of these: the format is [#,#,...,#] with # representing one number for each parameter giving the parsing state to use for that parameter, alternatively just a single number (#) indicating how many parameters to ignore (parsing state 0). The option [content-state] is used to give the parsing state to use for the contents of a begin-end group. The main parsing states are 0 to ignore and 1 to count as text.

Parsing instructions which may be used anywhere are:
@ -                         :
  %TC:break [title]         add subcount break point here
  %TC:incbib                include bibliography (same as running with -incbib)
  %TC:ignore                ignore region, end with %TC:endignore
  %TC:insert [code]         insert code for TeXcount to process as TeX code
  %TC:subst [from] [to]     replace string thoughout document
  %TC:newtemplate           start a new template, ie delete the existing one
  %TC:template [template]   add another line to the template specification
See the documentation for more details.

Command line options and most %TC commands (prefixed by % rather than %TC:) may be placed in an options file. This is particularly useful for defining your own output templates and macro handling rules.

::::::::::::::::::::::::::::::::::::::::
"""


def main():
    G.main = get_main()
    _build_globals()
    main_main(sys.argv[1:])


if __name__ == "__main__":
    main()