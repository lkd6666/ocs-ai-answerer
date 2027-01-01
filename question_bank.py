#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""用户题库管理、多格式解析导入与相似度匹配模块。

支持零额外依赖解析 CSV / TSV / JSON / JSONL / Excel (.xlsx / .xlsm)，
并支持按题目相似度与选项相似度阈值（0-100%）命中返回或回退至 AI。
"""

from __future__ import annotations

import csv
import difflib
import hashlib
import io
import json
import math
import re
import sqlite3
import unicodedata
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path
from threading import RLock
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple


DEFAULT_QUESTION_BANK_FILE = 'user_question_banks.sqlite3'
MAX_IMPORT_FILE_BYTES = 32 * 1024 * 1024
MAX_ZIP_ENTRY_BYTES = 20 * 1024 * 1024
MAX_ZIP_TOTAL_BYTES = 100 * 1024 * 1024
MAX_IMPORT_ROWS = 100000
MAX_PREVIEW_SAMPLES = 8

QUESTION_TYPES = ('single', 'multiple', 'judgement', 'completion')
QUESTION_TYPE_LABELS = {
    'single': '单选题',
    'multiple': '多选题',
    'judgement': '判断题',
    'completion': '填空题',
    'unknown': '未指定',
}

DEFAULT_SETTINGS: Dict[str, Any] = {
    'enabled': True,
    'question_match_threshold': 80.0,
    'option_match_threshold': 80.0,
    'match_logic': 'and',  # and | or | question_only
    'ignore_case': True,
    'ignore_punctuation': True,
    'normalize_whitespace': True,
    'normalize_latex': True,
    'strip_option_prefixes': True,
    'enable_strict_guards': True,
    'allow_unique_answer_relax': True,
    'answer_mode': 'match_options',  # match_options | direct
    'skip_image_questions': True,
    'allow_partial_multiple': False,
    'log_hits': True,
    'rag_enabled': True,
    'rag_min_score': 40.0,
    'rag_top_k': 3,
}

NORMALIZATION_SETTING_KEYS = (
    'ignore_case',
    'ignore_punctuation',
    'normalize_whitespace',
    'normalize_latex',
    'strip_option_prefixes',
)

FIELD_ALIASES: Dict[str, Tuple[str, ...]] = {
    'question': (
        'question', 'title', 'stem', 'q', 'subject', 'problem', 'content', 'prompt',
        '题目', '题干', '问题', '试题', '题目内容', '试题内容', '题面',
    ),
    'answer': (
        'answer', 'ans', 'correct', 'correct_answer', 'right_answer', 'solution', 'result', 'key',
        '答案', '正确答案', '参考答案', '标准答案', '处理后答案', '解答', '答案内容',
    ),
    'options': (
        'options', 'choices', 'option', 'selects', 'answer_options', 'items',
        '选项', '备选项', '候选答案', '选项内容', '全部选项',
    ),
    'type': (
        'type', 'q_type', 'question_type', 'category', 'kind',
        '题型', '题目类型', '类型', '试题类型',
    ),
    'explanation': (
        'explanation', 'analysis', 'note', 'remark', 'explain', 'detail',
        '解析', '答案解析', '题目解析', '备注', '说明', '思考过程',
    ),
}

OPTION_COLUMN_PATTERNS = (
    re.compile(r'^(?:option|opt|choice|select|item)[_\-\s]*([a-hA-H1-8])$', re.IGNORECASE),
    re.compile(r'^(?:选项|备选项|答案选项)[_\-\s]*([a-hA-H1-8])$', re.IGNORECASE),
    re.compile(r'^([a-hA-H])$'),
)

PUNCTUATION_STRIP_PATTERN = re.compile(
    r'[。，、；：？！“”‘’（）()【】\[\]《》〈〉「」『』.,;:?!"\'`~·—–…_|\u3000]'
)
HTML_TAG_PATTERN = re.compile(r'<[^>]+>')
LEADING_TYPE_TAG_PATTERN = re.compile(
    r'^\s*(?:\[\s*(?:单选|多选|判断|填空|不定项|单选题|多选题|判断题|填空题|是非题)\s*\]'
    r'|（\s*(?:单选|多选|判断|填空|不定项|单选题|多选题|判断题|填空题|是非题)\s*）'
    r'|\(\s*(?:单选|多选|判断|填空|不定项|单选题|多选题|判断题|填空题|是非题)\s*\))\s*'
)
LEADING_QUESTION_NO_PATTERN = re.compile(
    r'^\s*(?:第\s*\d{1,5}\s*题[：:、.\s]*|\d{1,4}\s*[、．]\s*|\d{1,4}\s*\.\s+(?![\d=]))'
)
OPTION_PREFIX_PATTERN = re.compile(r'^\s*(?:[\(（]\s*[A-Za-z]\s*[\)）]|[A-Za-z]\s*[.、．:：)）])\s*')
STANDALONE_OPTION_LABEL_PATTERN = re.compile(r'^\s*(?:[\(（]\s*[A-Za-z]\s*[\)）]|[A-Za-z]\s*[.、．:：)）])\s*$')
PARENTHETICAL_NOTE_PATTERN = re.compile(r'[\(（][^()（）]{2,40}[\)）]')
EMPTY_BLANK_PATTERN = re.compile(r'(?:[\(（]\s*[\)）]|_{2,})')
NUMBER_TOKEN_PATTERN = re.compile(r'\d+(?:\.\d+)?')
ASCII_WORD_PATTERN = re.compile(r'[a-z0-9]+')
IMAGE_PLACEHOLDER_PATTERN = re.compile(r'\[图片\s*[:：]\s*https?://[^\]]+\]', re.IGNORECASE)
BOILERPLATE_STOP_PATTERN = re.compile(
    r'(?:下列关于|以下关于|下列说法正确的是|以下说法正确的是|下列说法不正确的是|以下说法不正确的是|'
    r'下列说法错误的是|以下说法错误的是|下面说法正确的是|下面说法错误的是|下列哪个|以下哪个|'
    r'哪项正确|哪项错误|请选择|下列属于|以下属于)'
)

LATEX_SYMBOLS = (
    ('\\alpha', 'α'), ('\\beta', 'β'), ('\\gamma', 'γ'), ('\\delta', 'δ'),
    ('\\theta', 'θ'), ('\\omega', 'ω'), ('\\Omega', 'Ω'), ('\\pi', 'π'),
    ('\\mu', 'μ'), ('\\varphi', 'φ'), ('\\phi', 'φ'), ('\\lambda', 'λ'),
    ('\\times', '×'), ('\\div', '÷'), ('\\cdot', '·'), ('\\pm', '±'),
    ('\\leq', '≤'), ('\\le', '≤'), ('\\geq', '≥'), ('\\ge', '≥'),
    ('\\neq', '≠'), ('\\ne', '≠'), ('\\approx', '≈'), ('\\infty', '∞'),
    ('\\degree', '°'), ('^\\circ', '°'),
)
LATEX_WRAPPER_PATTERN = re.compile(r'\\(?:text|mathrm|mathbf|mathit|operatorname)\s*\{([^{}]*)\}')
LATEX_SQRT_PATTERN = re.compile(r'\\sqrt\s*\{([^{}]*)\}')
LATEX_SUB_PATTERN = re.compile(r'_\s*\{([^{}]*)\}')
LATEX_SUP_PATTERN = re.compile(r'\^\s*\{([^{}]*)\}')

NEGATIVE_INTENT_MARKERS = (
    '不正确', '不属于', '不包括', '不包含', '不是', '不能', '不会', '不可',
    '不可能', '不存在', '不对', '无关', '错误', '错的', '未', '禁止', '不接',
    '不导通', '没有', '无法',
)

ANTONYM_TERM_PAIRS: Tuple[Tuple[str, str], ...] = (
    ('单相', '三相'),
    ('单极性', '双极性'),
    ('半波', '全波'),
    ('半桥', '全桥'),
    ('半控', '全控'),
    ('升压', '降压'),
    ('有源', '无源'),
    ('阻性', '感性'),
    ('电阻性', '电感性'),
    ('电压型', '电流型'),
    ('最大值', '最小值'),
    ('最大', '最小'),
    ('超前', '滞后'),
    ('增大', '减小'),
    ('升高', '降低'),
    ('上升', '下降'),
    ('加快', '减慢'),
    ('导通', '关断'),
    ('串联', '并联'),
    ('整流', '逆变'),
    ('连续', '断续'),
    ('正极', '负极'),
    ('阳极', '阴极'),
    ('正向', '反向'),
    ('输入', '输出'),
    ('交流', '直流'),
    ('大于', '小于'),
    ('高于', '低于'),
    ('之前', '之后'),
    ('之前', '以后'),
    ('正确', '错误'),
    ('相同', '相反'),
    ('同相', '反相'),
    ('共阴极', '共阳极'),
)
PURE_OPTION_LETTERS_PATTERN = re.compile(r'^[A-H](?:[\s#;,，、；/\\|]*[A-H])*$', re.IGNORECASE)
INLINE_OPTIONS_PATTERN = re.compile(
    r'(?:^|\s)([A-H])[.、．:：)）]\s*', re.IGNORECASE
)
CJK_SPACE_BETWEEN_PATTERN = re.compile(r'(?<=[\u3000-\u9fff\uff00-\uffef])\s+(?=[\u3000-\u9fff\uff00-\uffef])')
CJK_SPACE_BEFORE_ASCII_PATTERN = re.compile(r'(?<=[\u3000-\u9fff\uff00-\uffef])\s+(?=[A-Za-z0-9])')
ASCII_SPACE_BEFORE_CJK_PATTERN = re.compile(r'(?<=[A-Za-z0-9])\s+(?=[\u3000-\u9fff\uff00-\uffef])')
EXCEL_CELL_REF_PATTERN = re.compile(r'^([A-Z]+)(\d+)$', re.IGNORECASE)

POSITIVE_JUDGEMENT_TOKENS = {'正确', '对', 'true', 't', '√', '是', 'yes', 'y', '成立', '1', 'right'}
NEGATIVE_JUDGEMENT_TOKENS = {'错误', '错', 'false', 'f', '×', 'x', '否', 'no', 'n', '不成立', '0', 'wrong'}


def _now_iso() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _strip_ns(tag: str) -> str:
    return tag.rsplit('}', 1)[-1] if '}' in tag else tag


def _clean_key(key: Any) -> str:
    text = unicodedata.normalize('NFKC', str(key or '')).strip().casefold()
    return re.sub(r'[\s_\-]+', '', text)


def _format_excel_number(raw: str) -> str:
    text = raw.strip()
    if not text:
        return ''
    try:
        num = float(text)
    except ValueError:
        return text
    if math.isfinite(num) and num.is_integer() and 'e' not in text.casefold() and '.' in text:
        if abs(num) < 1e15:
            return str(int(num))
    return text


def _excel_col_index(col_letters: str) -> int:
    index = 0
    for ch in col_letters.upper():
        index = index * 26 + (ord(ch) - 64)
    return index - 1


def _decode_text_bytes(raw: bytes) -> str:
    if not raw:
        return ''
    if raw.startswith((b'\xff\xfe', b'\xfe\xff')):
        try:
            return raw.decode('utf-16')
        except UnicodeDecodeError as exc:
            raise ValueError('无法按 UTF-16 解码文件，请另存为 UTF-8 格式。') from exc
    if raw.startswith(b'\xef\xbb\xbf'):
        try:
            return raw.decode('utf-8-sig')
        except UnicodeDecodeError as exc:
            raise ValueError('无法按 UTF-8 解码文件，请检查文件编码。') from exc
    for encoding in ('utf-8', 'gb18030'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValueError('无法识别文件编码，请将文件另存为 UTF-8 或 GBK/GB18030 编码后重试。')


def _strip_html(text: str) -> str:
    if '<' not in text:
        return text
    text = re.sub(r'<\s*br\s*/?\s*>', '\n', text, flags=re.IGNORECASE)
    return HTML_TAG_PATTERN.sub('', text)


def _drop_standalone_option_labels(options: Sequence[str], settings: Dict[str, Any]) -> List[str]:
    """过滤 OCS 按行拆分后残留的独立选项字母行（如 ['A.', '北京', 'B.', '上海']）。"""
    cleaned = [str(opt).strip() for opt in (options or []) if str(opt).strip()]
    if not settings.get('strip_option_prefixes', True) or len(cleaned) < 2:
        return cleaned
    filtered = [opt for opt in cleaned if not STANDALONE_OPTION_LABEL_PATTERN.fullmatch(opt)]
    return filtered if filtered else cleaned


def _normalize_latex(text: str) -> str:
    value = text
    if '\\' not in value and '_{' not in value and '^{' not in value and '$' not in value:
        return value
    value = value.replace('$', '')
    for src, dst in LATEX_SYMBOLS:
        value = value.replace(src, dst)
    for _ in range(3):
        updated = LATEX_WRAPPER_PATTERN.sub(r'\1', value)
        updated = LATEX_SQRT_PATTERN.sub(r'√\1', updated)
        updated = LATEX_SUB_PATTERN.sub(r'\1', updated)
        updated = LATEX_SUP_PATTERN.sub(r'^\1', updated)
        if updated == value:
            break
        value = updated
    value = value.replace('{', '').replace('}', '')
    return value


def _strip_parenthetical_notes(text: str) -> str:
    """移除非空括号注释（如“（脉冲宽度调制）”），保留核心题干用于辅助比对。"""
    cleaned = unicodedata.normalize('NFKC', _strip_html(str(text or '')))
    cleaned = LEADING_TYPE_TAG_PATTERN.sub('', cleaned)
    cleaned = LEADING_QUESTION_NO_PATTERN.sub('', cleaned)
    stripped = PARENTHETICAL_NOTE_PATTERN.sub('', cleaned).strip()
    return stripped if stripped else cleaned


def _extract_numeric_tokens(text: str) -> Counter:
    nums: List[str] = []
    for raw in NUMBER_TOKEN_PATTERN.findall(text):
        try:
            val = float(raw)
            if math.isfinite(val):
                nums.append(str(int(val)) if val.is_integer() else f'{val:g}')
                continue
        except ValueError:
            pass
        nums.append(raw)
    return Counter(nums)


def _check_critical_mismatch(
    query_raw: str,
    query_norm: str,
    bank_raw: str,
    bank_norm: str,
) -> Tuple[bool, str]:
    """硬约束守卫：拦截改数字/型号、正反极性变化及成对专业限定词不一致的变体题。"""
    # 1. 关键数值与型号数字守卫（先清理空括号/下划线及题号前缀）
    q_clean = LEADING_QUESTION_NO_PATTERN.sub('', unicodedata.normalize('NFKC', _strip_html(query_raw)))
    b_clean = LEADING_QUESTION_NO_PATTERN.sub('', unicodedata.normalize('NFKC', _strip_html(bank_raw)))
    q_nums = _extract_numeric_tokens(_normalize_latex(q_clean))
    b_nums = _extract_numeric_tokens(_normalize_latex(b_clean))
    if q_nums != b_nums:
        q_desc = '/'.join(sorted(q_nums.elements())) or '无'
        b_desc = '/'.join(sorted(b_nums.elements())) or '无'
        return False, f'关键数值/型号不一致（当前 {q_desc} vs 题库 {b_desc}）'

    # 2. 否定词与极性守卫
    if query_norm.count('不') != bank_norm.count('不'):
        return False, '否定词「不」数量不一致，避免极性反转误命中'
    for marker in ('不正确', '错误', '不属于', '不包括', '无关', '非'):
        if (marker in query_norm) != (marker in bank_norm):
            return False, f'关键极性词「{marker}」不一致'

    # 3. 成对互斥限定词守卫（仅当一侧只含 A 而另一侧只含 B 时拦截）
    for left, right in ANTONYM_TERM_PAIRS:
        left_cf = left.casefold()
        right_cf = right.casefold()
        q_has_l, q_has_r = left_cf in query_norm, right_cf in query_norm
        b_has_l, b_has_r = left_cf in bank_norm, right_cf in bank_norm
        if (q_has_l and not q_has_r and b_has_r and not b_has_l):
            return False, f'关键限定词不一致（当前「{left}」vs 题库「{right}」）'
        if (q_has_r and not q_has_l and b_has_l and not b_has_r):
            return False, f'关键限定词不一致（当前「{right}」vs 题库「{left}」）'

    return True, ''


def _tokenize_for_tfidf(norm_text: str) -> Counter:
    """面向中英文工科题干的轻量分词：中文 2-gram + 英文/数字词元，自动弱化常见提问模板词。"""
    if not norm_text:
        return Counter()
    stripped = BOILERPLATE_STOP_PATTERN.sub('', norm_text)
    if len(stripped) < 2:
        stripped = norm_text
    tokens: List[str] = []
    compact = stripped.replace(' ', '')
    if len(compact) == 1:
        tokens.append(compact)
    else:
        for i in range(len(compact) - 1):
            bg = compact[i:i + 2]
            if not bg.isspace():
                tokens.append(bg)
    for word in ASCII_WORD_PATTERN.findall(stripped):
        if len(word) >= 2:
            tokens.append('w:' + word)
    return Counter(tokens)


def _tfidf_vector_and_norm(counter: Counter, idf: Dict[str, float]) -> Tuple[Dict[str, float], float]:
    vec: Dict[str, float] = {}
    sq_sum = 0.0
    for tok, cnt in counter.items():
        w = (1.0 + math.log(cnt)) * idf.get(tok, 1.0)
        vec[tok] = w
        sq_sum += w * w
    return vec, math.sqrt(sq_sum)


def _cosine_similarity_sparse(
    vec_a: Dict[str, float],
    norm_a: float,
    vec_b: Dict[str, float],
    norm_b: float,
) -> float:
    if not vec_a or not vec_b or norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    if len(vec_a) > len(vec_b):
        vec_a, vec_b = vec_b, vec_a
    dot = 0.0
    for tok, wa in vec_a.items():
        wb = vec_b.get(tok)
        if wb is not None:
            dot += wa * wb
    return max(0.0, min(100.0, (dot / (norm_a * norm_b)) * 100.0))


def _translate_bank_answer_text(entry: Dict[str, Any]) -> str:
    """将题库字母答案（如 B / BCD）还原为可读选项文本，便于 RAG 注入 AI。"""
    bank_answer = str(entry.get('answer') or '').strip()
    bank_options: List[str] = entry.get('options') or []
    q_type = entry.get('q_type', 'unknown')
    if not bank_answer or not bank_options or q_type == 'completion':
        return bank_answer
    if q_type == 'single':
        if not any(bank_answer.strip().casefold() == str(opt).strip().casefold() for opt in bank_options):
            idxs = _extract_option_label_indexes(bank_answer, len(bank_options))
            if len(idxs) == 1:
                return bank_options[idxs[0]]
    elif q_type == 'multiple':
        idxs = _extract_option_label_indexes(bank_answer, len(bank_options))
        if idxs:
            return ' # '.join(bank_options[i] for i in idxs)
    elif q_type == 'judgement':
        idxs = _extract_option_label_indexes(bank_answer, len(bank_options))
        if len(idxs) == 1:
            return bank_options[idxs[0]]
    return bank_answer


def normalize_text(
    text: Any,
    settings: Optional[Dict[str, Any]] = None,
    *,
    is_option: bool = False,
) -> str:
    """按配置对题目或选项做标准化，便于准确且可解释的相似度比较。"""
    cfg = settings or DEFAULT_SETTINGS
    value = unicodedata.normalize('NFKC', _strip_html(str(text or ''))).strip()
    if not value:
        return ''

    if cfg.get('normalize_latex', True):
        value = _normalize_latex(value)

    if is_option:
        if cfg.get('strip_option_prefixes', True):
            stripped = OPTION_PREFIX_PATTERN.sub('', value, count=1).strip()
            if stripped:
                value = stripped
    else:
        value = LEADING_TYPE_TAG_PATTERN.sub('', value)
        value = LEADING_QUESTION_NO_PATTERN.sub('', value)
        value = EMPTY_BLANK_PATTERN.sub('', value).strip()

    if cfg.get('ignore_case', True):
        value = value.casefold()

    if cfg.get('ignore_punctuation', True):
        value = PUNCTUATION_STRIP_PATTERN.sub('', value)

    if cfg.get('normalize_whitespace', True):
        value = re.sub(r'\s+', ' ', value).strip()
        value = CJK_SPACE_BETWEEN_PATTERN.sub('', value)
        value = CJK_SPACE_BEFORE_ASCII_PATTERN.sub('', value)
        value = ASCII_SPACE_BEFORE_CJK_PATTERN.sub('', value)

    return value.strip()


def _sequence_similarity(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    if left == right:
        return 100.0
    return difflib.SequenceMatcher(None, left, right, autojunk=False).ratio() * 100.0


def _counter_upper_bound(len_a: int, counter_a: Counter, len_b: int, counter_b: Counter) -> float:
    denom = len_a + len_b
    if denom == 0:
        return 0.0
    overlap = sum((counter_a & counter_b).values())
    return (2.0 * overlap / denom) * 100.0


def _match_options_score(
    query_norms: Sequence[str],
    bank_norms: Sequence[str],
) -> Tuple[Optional[float], Dict[int, int]]:
    """无序一对一最优匹配选项，并返回 (选项相似度百分比, bank_idx -> query_idx 映射)。"""
    if not query_norms or not bank_norms:
        return None, {}

    if len(query_norms) == len(bank_norms):
        # 精确乱序快路径
        remaining: Dict[str, List[int]] = {}
        for q_idx, q_opt in enumerate(query_norms):
            remaining.setdefault(q_opt, []).append(q_idx)
        exact_map: Dict[int, int] = {}
        all_exact = True
        for b_idx, b_opt in enumerate(bank_norms):
            bucket = remaining.get(b_opt)
            if bucket:
                exact_map[b_idx] = bucket.pop(0)
            else:
                all_exact = False
                break
        if all_exact:
            return 100.0, exact_map

    pairs: List[Tuple[float, int, int]] = []
    for b_idx, b_opt in enumerate(bank_norms):
        for q_idx, q_opt in enumerate(query_norms):
            score = _sequence_similarity(q_opt, b_opt)
            pairs.append((score, b_idx, q_idx))
    pairs.sort(key=lambda item: item[0], reverse=True)

    used_bank: set[int] = set()
    used_query: set[int] = set()
    bank_to_query: Dict[int, int] = {}
    total_score = 0.0

    for score, b_idx, q_idx in pairs:
        if b_idx in used_bank or q_idx in used_query:
            continue
        used_bank.add(b_idx)
        used_query.add(q_idx)
        bank_to_query[b_idx] = q_idx
        total_score += score

    denom = max(len(query_norms), len(bank_norms))
    return (total_score / denom) if denom else None, bank_to_query


def _looks_like_judgement_options(options: Sequence[str]) -> bool:
    if len(options) != 2:
        return False
    norms = {normalize_text(opt, is_option=True) for opt in options}
    has_pos = any(tok in POSITIVE_JUDGEMENT_TOKENS for tok in norms)
    has_neg = any(tok in NEGATIVE_JUDGEMENT_TOKENS for tok in norms)
    return has_pos and has_neg


def normalize_question_type(raw: Any) -> str:
    if raw is None or raw == '':
        return 'unknown'
    if isinstance(raw, bool):
        return 'unknown'
    if isinstance(raw, (int, float)) and str(raw).rstrip('0').rstrip('.') in {'0', '1', '3', '4'}:
        code = int(raw)
        return {0: 'single', 1: 'multiple', 3: 'completion', 4: 'judgement'}.get(code, 'unknown')
    text = unicodedata.normalize('NFKC', str(raw)).strip().casefold()
    if text in {'0', 'single', 'singlechoice', 'single_choice', 'radio', '单选', '单选题', '单项选择', '单项选择题'}:
        return 'single'
    if text in {'1', 'multiple', 'multi', 'multiplechoice', 'multiple_choice', 'checkbox', '多选', '多选题', '多项选择', '多项选择题', '不定项', '不定项选择'}:
        return 'multiple'
    if text in {'3', 'completion', 'fill', 'blank', 'short', '填空', '填空题', '简答', '简答题', '问答', '问答题', '主观题'}:
        return 'completion'
    if text in {'4', 'judgement', 'judgment', 'judge', 'tf', 'truefalse', 'bool', 'boolean', '判断', '判断题', '是非', '是非题', '对错'}:
        return 'judgement'
    if '多选' in text or '不定项' in text:
        return 'multiple'
    if '单选' in text:
        return 'single'
    if '判断' in text or '是非' in text:
        return 'judgement'
    if '填空' in text or '简答' in text:
        return 'completion'
    return 'unknown'


def _extract_option_label_indexes(text: str, option_count: int) -> List[int]:
    if not text or option_count <= 0:
        return []
    cleaned = unicodedata.normalize('NFKC', str(text)).strip()
    cleaned = re.sub(r'^(?:答案[是为：:\s]*|正确答案[是为：:\s]*|参考答案[是为：:\s]*|选择[：:\s]*)', '', cleaned).strip()
    if not cleaned:
        return []
    max_label = chr(64 + min(option_count, 26))

    # 纯字母组合：如 "B" / "AB" / "A,C" / "A#B#D" / "选项B"
    normalized_label_str = re.sub(r'(?:选项|option)\s*', '', cleaned, flags=re.IGNORECASE).strip()
    if re.fullmatch(rf'[A-{max_label}](?:[\s#;,，、；/\\|]+[A-{max_label}])*', normalized_label_str, re.IGNORECASE):
        indexes: List[int] = []
        for ch in re.findall(rf'[A-{max_label}]', normalized_label_str.upper()):
            idx = ord(ch) - 65
            if 0 <= idx < option_count and idx not in indexes:
                indexes.append(idx)
        return indexes

    # 连续字母如 "ACD"
    if re.fullmatch(rf'[A-{max_label}]{{2,{min(option_count, 8)}}}', normalized_label_str, re.IGNORECASE):
        indexes = []
        for ch in normalized_label_str.upper():
            idx = ord(ch) - 65
            if 0 <= idx < option_count and idx not in indexes:
                indexes.append(idx)
        return indexes
    return []


def _is_pure_letter_answer(answer: str) -> bool:
    cleaned = unicodedata.normalize('NFKC', str(answer or '')).strip()
    cleaned = re.sub(r'^(?:答案[是为：:\s]*|正确答案[是为：:\s]*)', '', cleaned).strip()
    return bool(cleaned and PURE_OPTION_LETTERS_PATTERN.fullmatch(cleaned))


def _infer_question_type(raw_type: str, options: List[str], answer: str) -> str:
    if raw_type in QUESTION_TYPES:
        return raw_type
    ans_norm = unicodedata.normalize('NFKC', str(answer or '')).strip().casefold()
    if _looks_like_judgement_options(options):
        return 'judgement'
    if not options and ans_norm in (POSITIVE_JUDGEMENT_TOKENS | NEGATIVE_JUDGEMENT_TOKENS) - {'0', '1', 'x', 't', 'f', 'y', 'n'}:
        return 'judgement'
    if options:
        if '#' in answer:
            return 'multiple'
        indexes = _extract_option_label_indexes(answer, len(options))
        if len(indexes) > 1:
            return 'multiple'
        return 'single'
    return 'completion'


def parse_options_field(value: Any, separator: str = 'auto') -> List[str]:
    """将多种形式的选项字段统一解析为选项文本列表。"""
    if value is None or value == '':
        return []
    if isinstance(value, list):
        items: List[str] = []
        for elem in value:
            if elem is None:
                continue
            if isinstance(elem, dict):
                label = elem.get('label') or elem.get('key') or elem.get('name') or ''
                text = elem.get('text') or elem.get('value') or elem.get('content') or ''
                combined = f'{label}. {text}'.strip() if label and text and not str(text).startswith(str(label)) else str(text or label).strip()
                if combined:
                    items.append(combined)
            else:
                text = str(elem).strip()
                if text:
                    items.append(text)
        return items
    if isinstance(value, dict):
        # 例如 {"A": "甲", "B": "乙"}，按 A/B/C/D 顺序排列
        entries = [(str(k).strip(), '' if v is None else str(v).strip()) for k, v in value.items()]
        if entries and all(re.fullmatch(r'[A-Za-z]', k) for k, _ in entries):
            entries.sort(key=lambda item: item[0].upper())
        return [v for _, v in entries if v]

    text = str(value).strip()
    if not text:
        return []

    # 尝试解析 JSON 字符串形式的数组或对象
    if (text.startswith('[') and text.endswith(']')) or (text.startswith('{') and text.endswith('}')):
        try:
            decoded = json.loads(text)
            if isinstance(decoded, (list, dict)):
                return parse_options_field(decoded, separator=separator)
        except json.JSONDecodeError:
            pass

    if separator and separator != 'auto':
        if separator == '\\n' or separator == 'newline':
            parts = text.splitlines()
        else:
            parts = text.split(separator)
        return [p.strip() for p in parts if p.strip()]

    # 自动识别常见分隔符
    if '\n' in text:
        parts = [p.strip() for p in text.splitlines() if p.strip()]
        if len(parts) >= 2:
            return parts
    for sep in ('||', ';;', '｜', '|', '；', ';', '#'):
        if sep in text:
            parts = [p.strip() for p in text.split(sep) if p.strip()]
            if len(parts) >= 2:
                return parts

    # 识别单行 "A. 甲 B. 乙 C. 丙 D. 丁"
    matches = list(INLINE_OPTIONS_PATTERN.finditer(text))
    if len(matches) >= 2:
        labels = [m.group(1).upper() for m in matches]
        if labels[0] == 'A' and all(ord(labels[i]) == ord(labels[i - 1]) + 1 for i in range(1, len(labels))):
            parts = []
            for idx, match in enumerate(matches):
                start = match.end()
                end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
                segment = text[start:end].strip()
                if segment:
                    parts.append(segment)
            if len(parts) >= 2:
                return parts

    return [text]


def _normalize_answer_value(value: Any) -> str:
    if value is None:
        return ''
    if isinstance(value, bool):
        return '正确' if value else '错误'
    if isinstance(value, (int, float)):
        if isinstance(value, float) and math.isfinite(value) and value.is_integer():
            return str(int(value))
        return str(value)
    if isinstance(value, list):
        parts = [_normalize_answer_value(item).strip() for item in value]
        return '#'.join(p for p in parts if p)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value).strip()


def _detect_option_columns(columns: Sequence[str]) -> List[str]:
    found: List[Tuple[str, str]] = []
    for col in columns:
        cleaned = unicodedata.normalize('NFKC', str(col or '')).strip()
        for pattern in OPTION_COLUMN_PATTERNS:
            match = pattern.fullmatch(cleaned)
            if match:
                key = match.group(1).upper()
                found.append((key, col))
                break
    # 至少要有 A/B 或 1/2 两列才算多列选项，避免误把普通单字母列当选项
    if len(found) < 2:
        return []
    found.sort(key=lambda item: (0 if item[0].isalpha() else 1, item[0]))
    seen: set[str] = set()
    ordered: List[str] = []
    for key, col in found:
        if key not in seen:
            seen.add(key)
            ordered.append(col)
    return ordered


def suggest_column_mapping(columns: Sequence[str]) -> Dict[str, Any]:
    """根据列名中英文别名自动推荐列映射。"""
    cleaned_pairs = [(col, _clean_key(col)) for col in columns]
    detected_option_cols = _detect_option_columns(columns)
    detected_option_set = set(detected_option_cols)
    mapping: Dict[str, Any] = {
        'question': None,
        'answer': None,
        'options': None,
        'option_columns': [],
        'type': None,
        'explanation': None,
    }
    used: set[str] = set()

    for field, aliases in FIELD_ALIASES.items():
        alias_keys = [_clean_key(a) for a in aliases]
        for col, ckey in cleaned_pairs:
            if col in used:
                continue
            if field == 'options' and col in detected_option_set:
                continue
            if ckey in alias_keys:
                mapping[field] = col
                used.add(col)
                break
        if mapping[field] is None:
            for col, ckey in cleaned_pairs:
                if col in used or not ckey:
                    continue
                if field == 'options' and col in detected_option_set:
                    continue
                if any(len(a) >= 2 and a in ckey for a in alias_keys):
                    mapping[field] = col
                    used.add(col)
                    break

    option_cols = [c for c in detected_option_cols if c not in used]
    if mapping['options'] is None and len(option_cols) >= 2:
        mapping['option_columns'] = option_cols
    return mapping


def _sanitize_xml_bytes(data: bytes, entry_name: str) -> bytes:
    if len(data) > MAX_ZIP_ENTRY_BYTES:
        raise ValueError(f'Excel 内部文件 {entry_name} 超过大小限制。')
    lower_head = data[:65536].lower()
    if b'<!doctype' in lower_head or b'<!entity' in lower_head:
        raise ValueError('检测到不安全的 XML 声明，已拒绝解析。')
    return data


def _read_xlsx_shared_strings(archive: zipfile.ZipFile) -> List[str]:
    names = {name.lstrip('/'): name for name in archive.namelist()}
    key = 'xl/sharedStrings.xml'
    if key not in names:
        # 大小写不敏感匹配
        lower_map = {k.lower(): v for k, v in names.items()}
        if key.lower() not in lower_map:
            return []
        real_name = lower_map[key.lower()]
    else:
        real_name = names[key]

    xml_bytes = _sanitize_xml_bytes(archive.read(real_name), real_name)
    root = ET.fromstring(xml_bytes)
    shared: List[str] = []
    for si in root:
        if _strip_ns(si.tag) != 'si':
            continue
        parts: List[str] = []
        for elem in si.iter():
            if _strip_ns(elem.tag) == 't' and elem.text:
                parts.append(elem.text)
        shared.append(''.join(parts))
    return shared


def _resolve_zip_path(base_dir: str, target: str) -> str:
    if target.startswith('/'):
        return target.lstrip('/')
    parts = [p for p in (base_dir.split('/') + target.split('/')) if p and p != '.']
    normalized: List[str] = []
    for part in parts:
        if part == '..':
            if normalized:
                normalized.pop()
        else:
            normalized.append(part)
    return '/'.join(normalized)


def _read_xlsx_workbook_sheets(archive: zipfile.ZipFile) -> List[Tuple[str, str]]:
    names = archive.namelist()
    name_map = {n.lstrip('/'): n for n in names}
    lower_map = {k.lower(): v for k, v in name_map.items()}

    wb_name = lower_map.get('xl/workbook.xml')
    if not wb_name:
        # 回退到直接扫描 worksheets
        sheets = sorted(n for n in names if re.match(r'^xl/worksheets/sheet\d+\.xml$', n, re.IGNORECASE))
        if not sheets:
            raise ValueError('Excel 文件中未找到有效的工作表。')
        return [(Path(path).stem, path) for path in sheets]

    rel_targets: Dict[str, str] = {}
    rels_name = lower_map.get('xl/_rels/workbook.xml.rels')
    if rels_name:
        rels_root = ET.fromstring(_sanitize_xml_bytes(archive.read(rels_name), rels_name))
        for rel in rels_root:
            if _strip_ns(rel.tag) != 'Relationship':
                continue
            rid = rel.attrib.get('Id', '')
            target = rel.attrib.get('Target', '')
            rel_type = rel.attrib.get('Type', '')
            if rid and target and (not rel_type or 'worksheet' in rel_type.lower()):
                rel_targets[rid] = _resolve_zip_path('xl', target)

    wb_root = ET.fromstring(_sanitize_xml_bytes(archive.read(wb_name), wb_name))
    result: List[Tuple[str, str]] = []
    for elem in wb_root.iter():
        if _strip_ns(elem.tag) != 'sheet':
            continue
        title = elem.attrib.get('name', '').strip() or f'Sheet{len(result) + 1}'
        rid = ''
        for attr_name, attr_val in elem.attrib.items():
            if _strip_ns(attr_name) == 'id':
                rid = attr_val
                break
        target = rel_targets.get(rid, '')
        resolved = lower_map.get(target.lower()) if target else None
        if not resolved:
            fallback_idx = len(result) + 1
            resolved = lower_map.get(f'xl/worksheets/sheet{fallback_idx}.xml')
        if resolved:
            result.append((title, resolved))

    if not result:
        sheets = sorted(n for n in names if re.match(r'^xl/worksheets/sheet\d+\.xml$', n, re.IGNORECASE))
        result = [(Path(path).stem, path) for path in sheets]
    if not result:
        raise ValueError('Excel 文件中未找到有效的工作表。')
    return result


def _parse_xlsx_sheet_rows(archive: zipfile.ZipFile, sheet_path: str, shared_strings: List[str]) -> List[List[str]]:
    xml_bytes = _sanitize_xml_bytes(archive.read(sheet_path), sheet_path)
    root = ET.fromstring(xml_bytes)
    rows: List[List[str]] = []

    for elem in root.iter():
        if _strip_ns(elem.tag) != 'sheetData':
            continue
        for row_elem in elem:
            if _strip_ns(row_elem.tag) != 'row':
                continue
            row_values: Dict[int, str] = {}
            next_col = 0
            for cell in row_elem:
                if _strip_ns(cell.tag) != 'c':
                    continue
                ref = cell.attrib.get('r', '')
                match = EXCEL_CELL_REF_PATTERN.match(ref)
                col_idx = _excel_col_index(match.group(1)) if match else next_col
                next_col = col_idx + 1
                cell_type = cell.attrib.get('t', '')
                value_text = ''
                v_elem = None
                is_elem = None
                for child in cell:
                    cname = _strip_ns(child.tag)
                    if cname == 'v':
                        v_elem = child
                    elif cname == 'is':
                        is_elem = child
                if cell_type == 's':
                    if v_elem is not None and v_elem.text is not None:
                        try:
                            s_idx = int(v_elem.text.strip())
                            if 0 <= s_idx < len(shared_strings):
                                value_text = shared_strings[s_idx]
                        except ValueError:
                            value_text = v_elem.text
                elif cell_type == 'inlineStr':
                    if is_elem is not None:
                        value_text = ''.join(e.text for e in is_elem.iter() if _strip_ns(e.tag) == 't' and e.text)
                elif cell_type == 'b':
                    if v_elem is not None and v_elem.text is not None:
                        value_text = 'TRUE' if v_elem.text.strip() == '1' else 'FALSE'
                elif cell_type in ('str', 'e'):
                    value_text = v_elem.text or '' if v_elem is not None else ''
                else:
                    if v_elem is not None and v_elem.text is not None:
                        value_text = _format_excel_number(v_elem.text)

                if value_text != '':
                    row_values[col_idx] = value_text

            if row_values:
                width = max(row_values) + 1
                row = [row_values.get(idx, '') for idx in range(width)]
                rows.append(row)
                if len(rows) > MAX_IMPORT_ROWS + 1:
                    raise ValueError(f'导入行数超过上限（{MAX_IMPORT_ROWS} 行），请拆分后导入。')
        break
    return rows


def _parse_xlsx_bytes(raw: bytes, sheet_name: Optional[str] = None) -> Tuple[List[List[str]], List[str], str]:
    try:
        archive = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile as exc:
        raise ValueError('无法读取 Excel 文件，请确认文件未损坏且为有效的 .xlsx/.xlsm 格式。') from exc

    with archive:
        total_uncompressed = sum(info.file_size for info in archive.infolist())
        if total_uncompressed > MAX_ZIP_TOTAL_BYTES:
            raise ValueError('Excel 解压后体积过大，请拆分后导入。')
        sheets = _read_xlsx_workbook_sheets(archive)
        sheet_names = [name for name, _ in sheets]
        selected_name, selected_path = sheets[0]
        if sheet_name:
            matched = next(((n, p) for n, p in sheets if n == sheet_name), None)
            if not matched:
                raise ValueError(f'未找到工作表「{sheet_name}」。')
            selected_name, selected_path = matched
        shared_strings = _read_xlsx_shared_strings(archive)
        rows = _parse_xlsx_sheet_rows(archive, selected_path, shared_strings)
        return rows, sheet_names, selected_name


def _parse_xls_bytes(raw: bytes, sheet_name: Optional[str] = None) -> Tuple[List[List[str]], List[str], str]:
    try:
        import xlrd  # type: ignore
    except ImportError as exc:
        raise ValueError(
            '当前环境暂不支持直接解析旧版 .xls 二进制格式，请在 Excel/WPS 中另存为 .xlsx 或 .csv 后导入。'
        ) from exc

    book = xlrd.open_workbook(file_contents=raw)
    sheet_names = book.sheet_names()
    if not sheet_names:
        raise ValueError('Excel 文件中未找到有效工作表。')
    selected_name = sheet_name if (sheet_name and sheet_name in sheet_names) else sheet_names[0]
    sheet = book.sheet_by_name(selected_name)
    rows: List[List[str]] = []
    for r_idx in range(min(sheet.nrows, MAX_IMPORT_ROWS + 2)):
        values = []
        for c_idx in range(sheet.ncols):
            cell = sheet.cell(r_idx, c_idx)
            if cell.ctype == xlrd.XL_CELL_NUMBER:
                values.append(_format_excel_number(str(cell.value)))
            elif cell.ctype == xlrd.XL_CELL_BOOLEAN:
                values.append('TRUE' if cell.value else 'FALSE')
            else:
                values.append(str(cell.value).strip() if cell.value is not None else '')
        if any(v != '' for v in values):
            rows.append(values)
    return rows, sheet_names, selected_name


def _parse_csv_bytes(raw: bytes, *, force_delimiter: Optional[str] = None) -> List[List[str]]:
    text = _decode_text_bytes(raw)
    if not text.strip():
        return []
    delimiter = force_delimiter
    if not delimiter:
        sample = text[:8192]
        try:
            dialect = csv.Sniffer().sniff(sample, delimiters=',;\t')
            delimiter = dialect.delimiter
        except csv.Error:
            first_line = sample.splitlines()[0] if sample.splitlines() else ''
            if '\t' in first_line and ',' not in first_line:
                delimiter = '\t'
            elif ';' in first_line and ',' not in first_line:
                delimiter = ';'
            else:
                delimiter = ','
    reader = csv.reader(io.StringIO(text, newline=''), delimiter=delimiter)
    rows: List[List[str]] = []
    for row in reader:
        if any(str(cell).strip() != '' for cell in row):
            rows.append([str(cell) for cell in row])
            if len(rows) > MAX_IMPORT_ROWS + 1:
                raise ValueError(f'导入行数超过上限（{MAX_IMPORT_ROWS} 行），请拆分后导入。')
    return rows


def _extract_json_records(data: Any) -> Tuple[List[Dict[str, Any]], List[str]]:
    warnings: List[str] = []
    if isinstance(data, list):
        if not data:
            return [], warnings
        if all(isinstance(item, dict) for item in data):
            return data, warnings
        if all(isinstance(item, list) for item in data):
            return _table_rows_to_records(data, has_header=None)[0], warnings
        raise ValueError('JSON 数组元素必须为对象或数组。')

    if isinstance(data, dict):
        preferred_keys = ('questions', 'data', 'items', 'records', 'list', 'banks', '题库', '题目列表')
        for key in preferred_keys:
            val = data.get(key)
            if isinstance(val, list) and val and all(isinstance(item, dict) for item in val):
                return val, warnings
        list_dict_keys = [k for k, v in data.items() if isinstance(v, list) and v and all(isinstance(i, dict) for i in v)]
        if len(list_dict_keys) == 1:
            return data[list_dict_keys[0]], warnings
        # 单题对象
        if any(_clean_key(k) in {_clean_key(a) for a in FIELD_ALIASES['question']} for k in data.keys()):
            return [data], warnings
        # 平面键值对：{ "题目": "答案" }
        if data and all(not isinstance(v, dict) for v in data.values()):
            records = [{'question': str(k), 'answer': v} for k, v in data.items()]
            warnings.append('已将 JSON 键值对识别为「题目 -> 答案」格式。')
            return records, warnings
        raise ValueError('无法从 JSON 对象中识别题目列表，请使用对象数组或 {"题目": "答案"} 格式。')

    raise ValueError('JSON 顶层结构必须是数组或对象。')


def _parse_json_bytes(raw: bytes, *, jsonl: bool = False) -> Tuple[List[Dict[str, Any]], List[str]]:
    text = _decode_text_bytes(raw).strip()
    if not text:
        return [], []
    if jsonl:
        records: List[Dict[str, Any]] = []
        for idx, line in enumerate(text.splitlines(), 1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f'JSONL 第 {idx} 行解析失败：{exc.msg}') from exc
            if not isinstance(obj, dict):
                raise ValueError(f'JSONL 第 {idx} 行不是 JSON 对象。')
            records.append(obj)
            if len(records) > MAX_IMPORT_ROWS:
                raise ValueError(f'导入行数超过上限（{MAX_IMPORT_ROWS} 行），请拆分后导入。')
        return records, []
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(f'JSON 解析失败：{exc.msg}（第 {exc.lineno} 行）') from exc
    return _extract_json_records(data)


def _table_rows_to_records(
    rows: List[List[str]],
    *,
    has_header: Optional[bool] = None,
) -> Tuple[List[Dict[str, Any]], List[str], List[str]]:
    warnings: List[str] = []
    if not rows:
        return [], [], warnings
    max_cols = max(len(r) for r in rows)
    normalized_rows = [r + [''] * (max_cols - len(r)) for r in rows]

    first_row = [str(c).strip() for c in normalized_rows[0]]
    all_aliases = {_clean_key(a) for vals in FIELD_ALIASES.values() for a in vals}
    detected_header = any(_clean_key(cell) in all_aliases for cell in first_row if cell)
    if not detected_header:
        detected_header = bool(_detect_option_columns([c for c in first_row if c]))
    use_header = detected_header if has_header is None else bool(has_header)

    if use_header:
        columns: List[str] = []
        seen: Dict[str, int] = {}
        for idx, cell in enumerate(first_row):
            name = cell or f'列{idx + 1}'
            count = seen.get(name, 0)
            seen[name] = count + 1
            columns.append(name if count == 0 else f'{name}_{count + 1}')
        data_rows = normalized_rows[1:]
    else:
        columns = [f'列{idx + 1}' for idx in range(max_cols)]
        data_rows = normalized_rows
        if has_header is None:
            warnings.append('未检测到标准表头，已按无表头数据读取，请在列映射中确认对应列。')

    records = [dict(zip(columns, row)) for row in data_rows]
    return records, columns, warnings


def parse_question_bank_file(
    raw: bytes,
    filename: str,
    *,
    sheet_name: Optional[str] = None,
    column_mapping: Optional[Dict[str, Any]] = None,
    options_separator: str = 'auto',
    has_header: Optional[bool] = None,
    settings: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """解析用户上传的题库文件，返回结构化条目与预览信息。"""
    if not raw:
        raise ValueError('上传的文件为空。')
    if len(raw) > MAX_IMPORT_FILE_BYTES:
        raise ValueError(f'文件大小超过 {MAX_IMPORT_FILE_BYTES // (1024 * 1024)} MB 限制。')

    suffix = Path(filename or '').suffix.lower()
    detected_format = suffix.lstrip('.')
    sheet_names: List[str] = []
    selected_sheet = ''
    warnings: List[str] = []
    columns: List[str] = []
    records: List[Dict[str, Any]] = []

    if suffix in ('.xlsx', '.xlsm'):
        rows, sheet_names, selected_sheet = _parse_xlsx_bytes(raw, sheet_name=sheet_name)
        records, columns, tbl_warnings = _table_rows_to_records(rows, has_header=has_header)
        warnings.extend(tbl_warnings)
        detected_format = 'excel'
    elif suffix == '.xls':
        rows, sheet_names, selected_sheet = _parse_xls_bytes(raw, sheet_name=sheet_name)
        records, columns, tbl_warnings = _table_rows_to_records(rows, has_header=has_header)
        warnings.extend(tbl_warnings)
        detected_format = 'excel'
    elif suffix == '.csv':
        rows = _parse_csv_bytes(raw)
        records, columns, tbl_warnings = _table_rows_to_records(rows, has_header=has_header)
        warnings.extend(tbl_warnings)
        detected_format = 'csv'
    elif suffix == '.tsv':
        rows = _parse_csv_bytes(raw, force_delimiter='\t')
        records, columns, tbl_warnings = _table_rows_to_records(rows, has_header=has_header)
        warnings.extend(tbl_warnings)
        detected_format = 'tsv'
    elif suffix in ('.json',):
        records, j_warnings = _parse_json_bytes(raw, jsonl=False)
        warnings.extend(j_warnings)
        detected_format = 'json'
    elif suffix in ('.jsonl', '.ndjson'):
        records, j_warnings = _parse_json_bytes(raw, jsonl=True)
        warnings.extend(j_warnings)
        detected_format = 'jsonl'
    else:
        # 尝试按内容嗅探 JSON 或 CSV
        decoded = _decode_text_bytes(raw).lstrip()
        if decoded.startswith(('[', '{')):
            records, j_warnings = _parse_json_bytes(raw, jsonl=False)
            warnings.extend(j_warnings)
            detected_format = 'json'
        else:
            raise ValueError(f'暂不支持 {suffix or "无扩展名"} 文件，请上传 CSV、TSV、JSON、JSONL 或 Excel (.xlsx/.xlsm) 文件。')

    if not columns and records:
        seen_cols: set[str] = set()
        for record in records:
            for key in record.keys():
                if key not in seen_cols:
                    seen_cols.add(key)
                    columns.append(str(key))

    suggested = suggest_column_mapping(columns)
    # 无表头且未匹配任何别名时，按常见位置暂定
    if suggested['question'] is None and suggested['answer'] is None and len(columns) >= 2 and not column_mapping:
        if len(columns) == 2:
            suggested['question'], suggested['answer'] = columns[0], columns[1]
        elif len(columns) == 3:
            suggested['question'], suggested['options'], suggested['answer'] = columns[0], columns[1], columns[2]
        else:
            suggested['question'], suggested['answer'] = columns[0], columns[-1]

    effective_mapping = dict(suggested)
    if isinstance(column_mapping, dict):
        if column_mapping.get('option_columns') and 'options' not in column_mapping:
            effective_mapping['options'] = None
        if column_mapping.get('options') and 'option_columns' not in column_mapping:
            effective_mapping['option_columns'] = []
        for key in ('question', 'answer', 'options', 'type', 'explanation'):
            if key in column_mapping:
                val = column_mapping[key]
                effective_mapping[key] = str(val) if val else None
        if 'option_columns' in column_mapping:
            opt_cols = column_mapping['option_columns']
            effective_mapping['option_columns'] = [str(c) for c in opt_cols if c] if isinstance(opt_cols, list) else []

    q_col = effective_mapping.get('question')
    a_col = effective_mapping.get('answer')
    o_col = effective_mapping.get('options')
    opt_cols = effective_mapping.get('option_columns') or []
    t_col = effective_mapping.get('type')
    e_col = effective_mapping.get('explanation')

    parsed_items: List[Dict[str, Any]] = []
    skipped_count = 0
    letter_only_no_options = 0
    no_question_col_warning = not q_col or not a_col
    if no_question_col_warning:
        warnings.append('未能自动确定「题目列」或「答案列」，请在列映射中手动选择。')

    for record in records:
        if not q_col or not a_col:
            skipped_count += 1
            continue
        raw_q = record.get(q_col)
        raw_a = record.get(a_col)
        question = '' if raw_q is None else str(raw_q).strip()
        answer = _normalize_answer_value(raw_a)
        if not question or not answer:
            skipped_count += 1
            continue

        options: List[str] = []
        if o_col and record.get(o_col) not in (None, ''):
            options = parse_options_field(record.get(o_col), separator=options_separator)
        elif opt_cols:
            for col in opt_cols:
                val = record.get(col)
                if val is not None and str(val).strip() != '':
                    options.append(str(val).strip())

        raw_type = normalize_question_type(record.get(t_col) if t_col else None)
        q_type = _infer_question_type(raw_type, options, answer)
        if q_type == 'completion':
            options = []

        explanation = ''
        if e_col and record.get(e_col) is not None:
            explanation = str(record.get(e_col)).strip()

        if q_type in ('single', 'multiple') and not options and _is_pure_letter_answer(answer):
            letter_only_no_options += 1

        parsed_items.append({
            'question': question,
            'options': options,
            'answer': answer,
            'q_type': q_type,
            'explanation': explanation,
        })

    if letter_only_no_options:
        warnings.append(
            f'有 {letter_only_no_options} 条记录的答案仅包含选项字母（如 A/B），但缺少选项内容；'
            '为避免选项乱序导致误答，匹配时将跳过这类记录。'
        )
    if skipped_count and not no_question_col_warning:
        warnings.append(f'已跳过 {skipped_count} 条缺少题目或答案的空行/无效行。')

    return {
        'detected_format': detected_format,
        'sheet_names': sheet_names,
        'selected_sheet': selected_sheet,
        'columns': columns,
        'suggested_mapping': suggested,
        'effective_mapping': effective_mapping,
        'total_rows': len(records),
        'valid_count': len(parsed_items),
        'skipped_count': skipped_count,
        'warnings': warnings,
        'sample_items': parsed_items[:MAX_PREVIEW_SAMPLES],
        'items': parsed_items,
    }


def _compute_fingerprint(q_type: str, question_norm: str, options_norm: Sequence[str]) -> str:
    joined_options = '\x1f'.join(options_norm)
    payload = f"{q_type}\x1e{question_norm}\x1e{joined_options}"
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def _validate_settings(updates: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(current)
    for key in (
        'enabled', 'ignore_case', 'ignore_punctuation', 'normalize_whitespace',
        'normalize_latex', 'strip_option_prefixes', 'enable_strict_guards',
        'allow_unique_answer_relax', 'skip_image_questions', 'allow_partial_multiple',
        'log_hits', 'rag_enabled',
    ):
        if key in updates:
            val = updates[key]
            if isinstance(val, bool):
                merged[key] = val
            elif isinstance(val, str) and val.strip().lower() in ('true', 'false'):
                merged[key] = val.strip().lower() == 'true'
            else:
                raise ValueError(f'{key} 必须是布尔值。')

    for key in ('question_match_threshold', 'option_match_threshold', 'rag_min_score'):
        if key in updates:
            try:
                num = float(updates[key])
            except (TypeError, ValueError) as exc:
                raise ValueError(f'{key} 必须是 0 到 100 之间的数字。') from exc
            if not math.isfinite(num) or not (0.0 <= num <= 100.0):
                raise ValueError(f'{key} 必须在 0 到 100 之间。')
            merged[key] = round(num, 2)

    if 'rag_top_k' in updates:
        try:
            top_k = int(updates['rag_top_k'])
        except (TypeError, ValueError) as exc:
            raise ValueError('rag_top_k 必须是 1 到 5 之间的整数。') from exc
        if not (1 <= top_k <= 5):
            raise ValueError('rag_top_k 必须在 1 到 5 之间。')
        merged['rag_top_k'] = top_k

    if 'match_logic' in updates:
        logic = str(updates['match_logic']).strip().lower()
        if logic not in ('and', 'or', 'question_only'):
            raise ValueError('match_logic 仅支持 and、or 或 question_only。')
        merged['match_logic'] = logic

    if 'answer_mode' in updates:
        mode = str(updates['answer_mode']).strip().lower()
        if mode not in ('match_options', 'direct'):
            raise ValueError('answer_mode 仅支持 match_options 或 direct。')
        merged['answer_mode'] = mode

    return merged


def _validate_optional_threshold(value: Any, label: str) -> Optional[float]:
    if value is None or value == '':
        return None
    try:
        num = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'{label} 必须是 0 到 100 之间的数字。') from exc
    if not math.isfinite(num) or not (0.0 <= num <= 100.0):
        raise ValueError(f'{label} 必须在 0 到 100 之间。')
    return round(num, 2)


def _match_text_to_option(
    target_norm: str,
    raw_target: str,
    query_options: Sequence[str],
    query_norms: Sequence[str],
) -> Optional[int]:
    if not query_options:
        return None
    if target_norm:
        for idx, q_norm in enumerate(query_norms):
            if q_norm == target_norm:
                return idx
    raw_cf = raw_target.strip().casefold()
    if raw_cf:
        for idx, q_opt in enumerate(query_options):
            if q_opt.strip().casefold() == raw_cf:
                return idx
    # 保守模糊匹配：仅在目标较长且唯一高度匹配时启用
    if target_norm and len(target_norm) >= 2:
        best_idx = -1
        best_score = 0.0
        for idx, q_norm in enumerate(query_norms):
            score = _sequence_similarity(target_norm, q_norm)
            if score > best_score:
                best_score = score
                best_idx = idx
        if best_idx >= 0 and best_score >= 85.0:
            return best_idx
    return None


def _resolve_bank_answer(
    entry: Dict[str, Any],
    q_type: str,
    query_options: Sequence[str],
    query_norms: Sequence[str],
    bank_to_query: Dict[int, int],
    settings: Dict[str, Any],
) -> Tuple[Optional[str], Optional[str]]:
    """把题库答案安全映射为当前题目可用的答案字符串。

    返回 (resolved_answer, reject_reason)。若无法安全映射，resolved_answer 为 None。
    """
    bank_answer = str(entry.get('answer') or '').strip()
    bank_options: List[str] = entry.get('options') or []
    bank_norms: List[str] = entry.get('options_norm') or []
    answer_mode = settings.get('answer_mode', 'match_options')
    allow_partial = bool(settings.get('allow_partial_multiple', False))

    if not bank_answer:
        return None, '题库答案为空'

    effective_type = q_type if q_type in QUESTION_TYPES else entry.get('q_type', 'unknown')

    if effective_type == 'completion' or not query_options:
        if not bank_options and _is_pure_letter_answer(bank_answer) and effective_type in ('single', 'multiple'):
            return None, '答案仅为选项字母且缺少原选项'
        return bank_answer, None

    if effective_type == 'judgement':
        # 如果答案是字母且题库有选项，先换算为选项文本
        candidate = bank_answer
        if bank_options:
            idxs = _extract_option_label_indexes(bank_answer, len(bank_options))
            if len(idxs) == 1:
                candidate = bank_options[idxs[0]]
        elif _is_pure_letter_answer(bank_answer):
            return None, '判断题答案为字母且缺少原选项'

        cand_norm = normalize_text(candidate, settings, is_option=True)
        if cand_norm in POSITIVE_JUDGEMENT_TOKENS:
            for q_opt, q_norm in zip(query_options, query_norms):
                if q_norm in POSITIVE_JUDGEMENT_TOKENS:
                    return q_opt, None
            for q_opt in query_options:
                if any(tok in q_opt.casefold() for tok in ('正确', '对', 'true', '√', '是', 'yes')):
                    return q_opt, None
            return (query_options[0], None) if len(query_options) >= 1 else (candidate, None)

        if cand_norm in NEGATIVE_JUDGEMENT_TOKENS:
            for q_opt, q_norm in zip(query_options, query_norms):
                if q_norm in NEGATIVE_JUDGEMENT_TOKENS:
                    return q_opt, None
            for q_opt in query_options:
                if any(tok in q_opt.casefold() for tok in ('错误', '错', 'false', '×', '否', 'no')):
                    return q_opt, None
            return (query_options[1], None) if len(query_options) >= 2 else (candidate, None)

        # 直接匹配文本
        matched_idx = _match_text_to_option(cand_norm, candidate, query_options, query_norms)
        if matched_idx is not None:
            return query_options[matched_idx], None
        if answer_mode == 'direct':
            return candidate, None
        return None, '判断题答案无法映射到当前选项'

    if effective_type == 'single':
        if bank_options:
            # 若答案文本直接命中某个选项文本（如选项本身为 "C"、"A" 等编程语言/字母），优先按文本匹配
            has_label_prefix = bool(re.match(r'^\s*(?:选项|option)\s*[A-H]\s*$', bank_answer, re.IGNORECASE))
            if not has_label_prefix:
                ans_norm = normalize_text(bank_answer, settings, is_option=True)
                for b_idx, b_norm in enumerate(bank_norms):
                    if ans_norm and b_norm == ans_norm and b_idx in bank_to_query:
                        return query_options[bank_to_query[b_idx]], None

            label_idxs = _extract_option_label_indexes(bank_answer, len(bank_options))
            if len(label_idxs) == 1:
                b_idx = label_idxs[0]
                if b_idx in bank_to_query:
                    return query_options[bank_to_query[b_idx]], None
                if answer_mode == 'direct':
                    return bank_options[b_idx], None
                return None, '答案对应选项未能匹配到当前选项'

        elif _is_pure_letter_answer(bank_answer):
            # 没有题库选项，但当前选项里是否恰好就叫 "A"/"B"？
            ans_cf = bank_answer.strip().casefold()
            for q_opt in query_options:
                if q_opt.strip().casefold() == ans_cf:
                    return q_opt, None
            return None, '答案仅为选项字母且题库缺少选项文本'

        ans_norm = normalize_text(bank_answer, settings, is_option=True)
        matched_idx = _match_text_to_option(ans_norm, bank_answer, query_options, query_norms)
        if matched_idx is not None:
            return query_options[matched_idx], None
        if answer_mode == 'direct':
            return bank_answer, None
        return None, '答案无法映射到当前选项'

    if effective_type == 'multiple':
        resolved_indexes: List[int] = []
        missing_any = False

        if bank_options:
            label_idxs = _extract_option_label_indexes(bank_answer, len(bank_options))
            if label_idxs:
                for b_idx in label_idxs:
                    q_idx = bank_to_query.get(b_idx)
                    if q_idx is not None:
                        if q_idx not in resolved_indexes:
                            resolved_indexes.append(q_idx)
                    else:
                        missing_any = True
                if resolved_indexes and (allow_partial or not missing_any):
                    return '#'.join(query_options[i] for i in resolved_indexes), None
                if not allow_partial:
                    return None, '多选答案未能全部映射到当前选项'

        raw_parts = [p.strip() for p in re.split(r'[#;；、,\n\|]+', bank_answer) if p.strip()]
        if not raw_parts:
            return None, '多选答案为空'
        if not bank_options and all(_is_pure_letter_answer(p) for p in raw_parts):
            return None, '多选答案仅为选项字母且题库缺少选项文本'

        resolved_indexes = []
        missing_any = False
        for part in raw_parts:
            part_norm = normalize_text(part, settings, is_option=True)
            found_q: Optional[int] = None
            if bank_options:
                for b_idx, b_norm in enumerate(bank_norms):
                    if b_norm == part_norm and b_idx in bank_to_query:
                        found_q = bank_to_query[b_idx]
                        break
            if found_q is None:
                found_q = _match_text_to_option(part_norm, part, query_options, query_norms)
            if found_q is not None:
                if found_q not in resolved_indexes:
                    resolved_indexes.append(found_q)
            else:
                missing_any = True

        if resolved_indexes and (allow_partial or not missing_any):
            return '#'.join(query_options[i] for i in resolved_indexes), None
        if answer_mode == 'direct' and not missing_any:
            return '#'.join(raw_parts), None
        if answer_mode == 'direct' and allow_partial and resolved_indexes:
            return '#'.join(query_options[i] for i in resolved_indexes), None
        return None, '多选答案未能全部映射到当前选项'

    return bank_answer, None


def _is_type_compatible(query_type: str, entry_type: str) -> bool:
    if not query_type or query_type == 'unknown' or not entry_type or entry_type == 'unknown':
        return True
    return query_type == entry_type


class QuestionBankManager:
    """线程安全的用户题库管理器（SQLite 持久化 + 内存索引加速）。"""

    def __init__(self, db_path: str | Path = DEFAULT_QUESTION_BANK_FILE):
        self.db_path = Path(db_path)
        self._lock = RLock()
        self._cache_dirty = True
        self._cached_settings: Dict[str, Any] = dict(DEFAULT_SETTINGS)
        self._cached_entries: List[Dict[str, Any]] = []
        self._exact_index: Dict[str, List[Dict[str, Any]]] = {}
        self._tfidf_idf: Dict[str, float] = {}
        self._tfidf_inverted: Dict[str, List[int]] = {}
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA foreign_keys = ON')
        return conn

    def _init_db(self) -> None:
        with self._lock, closing(self._connect()) as conn, conn:
            conn.executescript('''
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS banks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    source_filename TEXT NOT NULL DEFAULT '',
                    source_format TEXT NOT NULL DEFAULT 'manual',
                    enabled INTEGER NOT NULL DEFAULT 1,
                    priority INTEGER NOT NULL DEFAULT 0,
                    question_threshold REAL,
                    option_threshold REAL,
                    match_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS entries (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    bank_id INTEGER NOT NULL,
                    question TEXT NOT NULL,
                    question_norm TEXT NOT NULL,
                    options_json TEXT NOT NULL DEFAULT '[]',
                    options_norm_json TEXT NOT NULL DEFAULT '[]',
                    answer TEXT NOT NULL,
                    q_type TEXT NOT NULL DEFAULT 'unknown',
                    explanation TEXT NOT NULL DEFAULT '',
                    fingerprint TEXT NOT NULL,
                    hit_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (bank_id) REFERENCES banks(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_entries_bank_id ON entries(bank_id);
                CREATE INDEX IF NOT EXISTS idx_entries_question_norm ON entries(question_norm);
                CREATE INDEX IF NOT EXISTS idx_entries_fingerprint ON entries(bank_id, fingerprint);
                CREATE INDEX IF NOT EXISTS idx_entries_q_type ON entries(q_type);
            ''')
            self._invalidate_cache()

    def _invalidate_cache(self) -> None:
        self._cache_dirty = True

    def _load_settings_unlocked(self, conn: sqlite3.Connection) -> Dict[str, Any]:
        row = conn.execute("SELECT value FROM settings WHERE key = 'matching'").fetchone()
        settings = dict(DEFAULT_SETTINGS)
        if row:
            try:
                loaded = json.loads(row['value'])
                if isinstance(loaded, dict):
                    settings = _validate_settings(loaded, DEFAULT_SETTINGS)
            except (ValueError, TypeError, json.JSONDecodeError):
                pass
        return settings

    def _ensure_cache_unlocked(self) -> None:
        if not self._cache_dirty:
            return
        with closing(self._connect()) as conn:
            settings = self._load_settings_unlocked(conn)
            rows = conn.execute('''
                SELECT e.id, e.bank_id, e.question, e.options_json, e.answer, e.q_type,
                       e.explanation, e.hit_count,
                       b.name AS bank_name, b.priority AS bank_priority,
                       b.question_threshold AS bank_q_threshold,
                       b.option_threshold AS bank_o_threshold,
                       b.enabled AS bank_enabled
                FROM entries e
                JOIN banks b ON b.id = e.bank_id
                WHERE b.enabled = 1
                ORDER BY b.priority DESC, e.id DESC
            ''').fetchall()

        entries: List[Dict[str, Any]] = []
        exact_index: Dict[str, List[Dict[str, Any]]] = {}
        doc_freq: Counter = Counter()
        for row in rows:
            try:
                options = json.loads(row['options_json'])
                if not isinstance(options, list):
                    options = []
            except json.JSONDecodeError:
                options = []
            q_norm = normalize_text(row['question'], settings, is_option=False)
            if not q_norm:
                continue
            q_core_norm = normalize_text(_strip_parenthetical_notes(row['question']), settings, is_option=False)
            if len(q_core_norm) < 4:
                q_core_norm = q_norm
            opts_norm = [normalize_text(opt, settings, is_option=True) for opt in options]
            tfidf_counts = _tokenize_for_tfidf(q_norm)
            for tok in tfidf_counts:
                doc_freq[tok] += 1
            item = {
                'id': row['id'],
                'bank_id': row['bank_id'],
                'bank_name': row['bank_name'],
                'bank_priority': row['bank_priority'],
                'bank_q_threshold': row['bank_q_threshold'],
                'bank_o_threshold': row['bank_o_threshold'],
                'question': row['question'],
                'question_norm': q_norm,
                'question_core_norm': q_core_norm,
                'question_len': len(q_norm),
                'question_counter': Counter(q_norm),
                'tfidf_counts': tfidf_counts,
                'tfidf_vec': {},
                'tfidf_norm': 0.0,
                'options': options,
                'options_norm': opts_norm,
                'answer': row['answer'],
                'q_type': row['q_type'],
                'explanation': row['explanation'],
                'hit_count': row['hit_count'],
            }
            entries.append(item)
            exact_index.setdefault(q_norm, []).append(item)

        total_docs = len(entries)
        tfidf_idf: Dict[str, float] = {
            tok: (math.log((total_docs + 1.0) / (df + 1.0)) + 1.0)
            for tok, df in doc_freq.items()
        }
        tfidf_inverted: Dict[str, List[int]] = {}
        for idx, item in enumerate(entries):
            vec, norm = _tfidf_vector_and_norm(item['tfidf_counts'], tfidf_idf)
            item['tfidf_vec'] = vec
            item['tfidf_norm'] = norm
            for tok in vec:
                tfidf_inverted.setdefault(tok, []).append(idx)

        self._cached_settings = settings
        self._cached_entries = entries
        self._exact_index = exact_index
        self._tfidf_idf = tfidf_idf
        self._tfidf_inverted = tfidf_inverted
        self._cache_dirty = False

    def get_settings(self) -> Dict[str, Any]:
        with self._lock:
            self._ensure_cache_unlocked()
            return dict(self._cached_settings)

    def update_settings(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(updates, dict):
            raise ValueError('设置数据必须是 JSON 对象。')
        with self._lock, closing(self._connect()) as conn, conn:
            current = self._load_settings_unlocked(conn)
            merged = _validate_settings(updates, current)
            conn.execute(
                "INSERT INTO settings (key, value) VALUES ('matching', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (json.dumps(merged, ensure_ascii=False),),
            )
            if any(merged[k] != current[k] for k in NORMALIZATION_SETTING_KEYS):
                rows = conn.execute('SELECT id, question, options_json, q_type FROM entries').fetchall()
                updates_batch = []
                for row in rows:
                    try:
                        opts = json.loads(row['options_json'])
                        if not isinstance(opts, list):
                            opts = []
                    except json.JSONDecodeError:
                        opts = []
                    q_norm = normalize_text(row['question'], merged, is_option=False)
                    o_norm = [normalize_text(o, merged, is_option=True) for o in opts]
                    fp = _compute_fingerprint(row['q_type'], q_norm, o_norm)
                    updates_batch.append((q_norm, json.dumps(o_norm, ensure_ascii=False), fp, row['id']))
                conn.executemany(
                    'UPDATE entries SET question_norm = ?, options_norm_json = ?, fingerprint = ? WHERE id = ?',
                    updates_batch,
                )
            self._invalidate_cache()
            return dict(merged)

    def _serialize_bank(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {
            'id': row['id'],
            'name': row['name'],
            'description': row['description'],
            'source_filename': row['source_filename'],
            'source_format': row['source_format'],
            'enabled': bool(row['enabled']),
            'priority': int(row['priority']),
            'question_threshold': row['question_threshold'],
            'option_threshold': row['option_threshold'],
            'match_count': int(row['match_count']),
            'entry_count': int(row['entry_count']) if 'entry_count' in row.keys() else 0,
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
        }

    def get_summary(self) -> Dict[str, Any]:
        with self._lock, closing(self._connect()) as conn:
            settings = self._load_settings_unlocked(conn)
            row = conn.execute('''
                SELECT
                    COUNT(*) AS bank_count,
                    COALESCE(SUM(CASE WHEN enabled = 1 THEN 1 ELSE 0 END), 0) AS enabled_bank_count,
                    COALESCE(SUM(match_count), 0) AS total_match_count
                FROM banks
            ''').fetchone()
            entry_count = conn.execute('SELECT COUNT(*) AS cnt FROM entries').fetchone()['cnt']
            return {
                'enabled': settings['enabled'],
                'bank_count': int(row['bank_count']),
                'enabled_bank_count': int(row['enabled_bank_count']),
                'entry_count': int(entry_count),
                'total_match_count': int(row['total_match_count']),
            }

    def list_banks(self) -> List[Dict[str, Any]]:
        with self._lock, closing(self._connect()) as conn:
            rows = conn.execute('''
                SELECT b.*, COUNT(e.id) AS entry_count
                FROM banks b
                LEFT JOIN entries e ON e.bank_id = b.id
                GROUP BY b.id
                ORDER BY b.priority DESC, b.id DESC
            ''').fetchall()
            return [self._serialize_bank(row) for row in rows]

    def get_bank(self, bank_id: int) -> Optional[Dict[str, Any]]:
        with self._lock, closing(self._connect()) as conn:
            row = conn.execute('''
                SELECT b.*, COUNT(e.id) AS entry_count
                FROM banks b
                LEFT JOIN entries e ON e.bank_id = b.id
                WHERE b.id = ?
                GROUP BY b.id
            ''', (bank_id,)).fetchone()
            return self._serialize_bank(row) if row else None

    def create_bank(
        self,
        name: str,
        *,
        description: str = '',
        source_filename: str = '',
        source_format: str = 'manual',
        enabled: bool = True,
        priority: int = 0,
        question_threshold: Any = None,
        option_threshold: Any = None,
    ) -> Dict[str, Any]:
        cleaned_name = str(name or '').strip()
        if not cleaned_name:
            raise ValueError('题库名称不能为空。')
        if len(cleaned_name) > 100:
            raise ValueError('题库名称不能超过 100 个字符。')
        q_th = _validate_optional_threshold(question_threshold, '题目阈值')
        o_th = _validate_optional_threshold(option_threshold, '选项阈值')
        try:
            prio = int(priority)
        except (TypeError, ValueError) as exc:
            raise ValueError('优先级必须是整数。') from exc
        now = _now_iso()
        with self._lock, closing(self._connect()) as conn, conn:
            cur = conn.execute('''
                INSERT INTO banks
                (name, description, source_filename, source_format, enabled, priority,
                 question_threshold, option_threshold, match_count, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            ''', (
                cleaned_name, str(description or '').strip()[:500],
                str(source_filename or '').strip()[:255], str(source_format or 'manual').strip()[:32],
                1 if enabled else 0, prio, q_th, o_th, now, now,
            ))
            bank_id = int(cur.lastrowid)
            self._invalidate_cache()
        return self.get_bank(bank_id)  # type: ignore[return-value]

    def update_bank(self, bank_id: int, updates: Dict[str, Any]) -> Dict[str, Any]:
        if not isinstance(updates, dict):
            raise ValueError('请求体必须是 JSON 对象。')
        with self._lock, closing(self._connect()) as conn, conn:
            row = conn.execute('SELECT * FROM banks WHERE id = ?', (bank_id,)).fetchone()
            if not row:
                raise KeyError('题库不存在。')
            name = str(updates.get('name', row['name']) or '').strip()
            if not name:
                raise ValueError('题库名称不能为空。')
            if len(name) > 100:
                raise ValueError('题库名称不能超过 100 个字符。')
            description = str(updates.get('description', row['description']) or '').strip()[:500]
            enabled = row['enabled']
            if 'enabled' in updates:
                enabled = 1 if bool(updates['enabled']) else 0
            priority = row['priority']
            if 'priority' in updates:
                try:
                    priority = int(updates['priority'])
                except (TypeError, ValueError) as exc:
                    raise ValueError('优先级必须是整数。') from exc
            q_th = row['question_threshold']
            if 'question_threshold' in updates:
                q_th = _validate_optional_threshold(updates['question_threshold'], '题目阈值')
            o_th = row['option_threshold']
            if 'option_threshold' in updates:
                o_th = _validate_optional_threshold(updates['option_threshold'], '选项阈值')
            conn.execute('''
                UPDATE banks
                SET name = ?, description = ?, enabled = ?, priority = ?,
                    question_threshold = ?, option_threshold = ?, updated_at = ?
                WHERE id = ?
            ''', (name, description, enabled, priority, q_th, o_th, _now_iso(), bank_id))
            self._invalidate_cache()
        return self.get_bank(bank_id)  # type: ignore[return-value]

    def delete_bank(self, bank_id: int) -> bool:
        with self._lock, closing(self._connect()) as conn, conn:
            cur = conn.execute('DELETE FROM banks WHERE id = ?', (bank_id,))
            self._invalidate_cache()
            return cur.rowcount > 0

    def import_items(
        self,
        items: Sequence[Dict[str, Any]],
        *,
        bank_id: Optional[int] = None,
        bank_name: Optional[str] = None,
        description: str = '',
        source_filename: str = '',
        source_format: str = 'manual',
        deduplicate: str = 'skip',
        question_threshold: Any = None,
        option_threshold: Any = None,
        priority: int = 0,
    ) -> Dict[str, Any]:
        if deduplicate not in ('skip', 'overwrite', 'keep_all'):
            raise ValueError('deduplicate 仅支持 skip、overwrite 或 keep_all。')
        if not items:
            raise ValueError('没有可导入的有效题目。')

        created_bank = False
        if bank_id is not None:
            bank = self.get_bank(bank_id)
            if not bank:
                raise KeyError('目标题库不存在。')
            target_bank_id = bank_id
        else:
            fallback_name = Path(source_filename).stem if source_filename else f'用户题库 {_now_iso()[:10]}'
            target_bank = self.create_bank(
                (bank_name or '').strip() or fallback_name,
                description=description,
                source_filename=source_filename,
                source_format=source_format,
                priority=priority,
                question_threshold=question_threshold,
                option_threshold=option_threshold,
            )
            target_bank_id = target_bank['id']
            created_bank = True

        imported = 0
        updated = 0
        skipped = 0
        now = _now_iso()

        with self._lock, closing(self._connect()) as conn, conn:
            settings = self._load_settings_unlocked(conn)
            existing_map: Dict[str, int] = {}
            if deduplicate in ('skip', 'overwrite'):
                for row in conn.execute(
                    'SELECT id, fingerprint FROM entries WHERE bank_id = ?', (target_bank_id,)
                ).fetchall():
                    existing_map.setdefault(row['fingerprint'], row['id'])

            for item in items:
                question = str(item.get('question') or '').strip()
                answer = _normalize_answer_value(item.get('answer'))
                if not question or not answer:
                    skipped += 1
                    continue
                options = parse_options_field(item.get('options', []))
                raw_type = normalize_question_type(item.get('q_type') or item.get('type'))
                q_type = _infer_question_type(raw_type, options, answer)
                if q_type == 'completion':
                    options = []
                explanation = str(item.get('explanation') or '').strip()

                q_norm = normalize_text(question, settings, is_option=False)
                o_norm = [normalize_text(o, settings, is_option=True) for o in options]
                fp = _compute_fingerprint(q_type, q_norm, o_norm)

                existing_id = existing_map.get(fp)
                if existing_id is not None and deduplicate == 'skip':
                    skipped += 1
                    continue
                if existing_id is not None and deduplicate == 'overwrite':
                    conn.execute('''
                        UPDATE entries
                        SET question = ?, question_norm = ?, options_json = ?, options_norm_json = ?,
                            answer = ?, q_type = ?, explanation = ?, updated_at = ?
                        WHERE id = ?
                    ''', (
                        question, q_norm,
                        json.dumps(options, ensure_ascii=False),
                        json.dumps(o_norm, ensure_ascii=False),
                        answer, q_type, explanation, now, existing_id,
                    ))
                    updated += 1
                    continue

                cur = conn.execute('''
                    INSERT INTO entries
                    (bank_id, question, question_norm, options_json, options_norm_json,
                     answer, q_type, explanation, fingerprint, hit_count, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
                ''', (
                    target_bank_id, question, q_norm,
                    json.dumps(options, ensure_ascii=False),
                    json.dumps(o_norm, ensure_ascii=False),
                    answer, q_type, explanation, fp, now, now,
                ))
                if deduplicate in ('skip', 'overwrite'):
                    existing_map[fp] = int(cur.lastrowid)
                imported += 1

            conn.execute('UPDATE banks SET updated_at = ? WHERE id = ?', (now, target_bank_id))
            self._invalidate_cache()

        return {
            'bank': self.get_bank(target_bank_id),
            'created_bank': created_bank,
            'imported': imported,
            'updated': updated,
            'skipped': skipped,
        }

    def _serialize_entry(self, row: sqlite3.Row) -> Dict[str, Any]:
        try:
            options = json.loads(row['options_json'])
            if not isinstance(options, list):
                options = []
        except json.JSONDecodeError:
            options = []
        return {
            'id': row['id'],
            'bank_id': row['bank_id'],
            'bank_name': row['bank_name'] if 'bank_name' in row.keys() else '',
            'question': row['question'],
            'options': options,
            'answer': row['answer'],
            'q_type': row['q_type'],
            'explanation': row['explanation'],
            'hit_count': int(row['hit_count']),
            'created_at': row['created_at'],
            'updated_at': row['updated_at'],
        }

    def list_entries(
        self,
        *,
        bank_id: Optional[int] = None,
        search: str = '',
        q_type: str = '',
        page: int = 1,
        page_size: int = 20,
    ) -> Dict[str, Any]:
        page = max(1, int(page))
        page_size = min(200, max(1, int(page_size)))
        clauses: List[str] = []
        params: List[Any] = []
        if bank_id is not None:
            clauses.append('e.bank_id = ?')
            params.append(bank_id)
        if q_type and q_type != 'all':
            clauses.append('e.q_type = ?')
            params.append(q_type)
        if search and search.strip():
            like = f'%{search.strip()}%'
            clauses.append('(e.question LIKE ? OR e.answer LIKE ? OR e.options_json LIKE ? OR e.explanation LIKE ?)')
            params.extend([like, like, like, like])
        where_sql = ('WHERE ' + ' AND '.join(clauses)) if clauses else ''

        with self._lock, closing(self._connect()) as conn:
            total = conn.execute(f'SELECT COUNT(*) AS cnt FROM entries e {where_sql}', params).fetchone()['cnt']
            offset = (page - 1) * page_size
            rows = conn.execute(f'''
                SELECT e.*, b.name AS bank_name
                FROM entries e
                JOIN banks b ON b.id = e.bank_id
                {where_sql}
                ORDER BY e.id DESC
                LIMIT ? OFFSET ?
            ''', [*params, page_size, offset]).fetchall()
            return {
                'data': [self._serialize_entry(row) for row in rows],
                'total': int(total),
                'page': page,
                'page_size': page_size,
                'total_pages': (int(total) + page_size - 1) // page_size if total else 0,
            }

    def add_entry(self, bank_id: int, data: Dict[str, Any]) -> Dict[str, Any]:
        if not self.get_bank(bank_id):
            raise KeyError('目标题库不存在。')
        question = str(data.get('question') or '').strip()
        answer = _normalize_answer_value(data.get('answer'))
        if not question or not answer:
            raise ValueError('题目和答案不能为空。')
        options = parse_options_field(data.get('options', []))
        q_type = _infer_question_type(normalize_question_type(data.get('q_type') or data.get('type')), options, answer)
        if q_type == 'completion':
            options = []
        explanation = str(data.get('explanation') or '').strip()
        now = _now_iso()

        with self._lock, closing(self._connect()) as conn, conn:
            settings = self._load_settings_unlocked(conn)
            q_norm = normalize_text(question, settings, is_option=False)
            o_norm = [normalize_text(o, settings, is_option=True) for o in options]
            fp = _compute_fingerprint(q_type, q_norm, o_norm)
            cur = conn.execute('''
                INSERT INTO entries
                (bank_id, question, question_norm, options_json, options_norm_json,
                 answer, q_type, explanation, fingerprint, hit_count, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)
            ''', (
                bank_id, question, q_norm,
                json.dumps(options, ensure_ascii=False),
                json.dumps(o_norm, ensure_ascii=False),
                answer, q_type, explanation, fp, now, now,
            ))
            entry_id = int(cur.lastrowid)
            conn.execute('UPDATE banks SET updated_at = ? WHERE id = ?', (now, bank_id))
            self._invalidate_cache()
            row = conn.execute(
                'SELECT e.*, b.name AS bank_name FROM entries e JOIN banks b ON b.id = e.bank_id WHERE e.id = ?',
                (entry_id,),
            ).fetchone()
            return self._serialize_entry(row)

    def update_entry(self, entry_id: int, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock, closing(self._connect()) as conn, conn:
            row = conn.execute('SELECT * FROM entries WHERE id = ?', (entry_id,)).fetchone()
            if not row:
                raise KeyError('题目不存在。')
            question = str(updates.get('question', row['question']) or '').strip()
            answer = _normalize_answer_value(updates.get('answer', row['answer']))
            if not question or not answer:
                raise ValueError('题目和答案不能为空。')
            if 'options' in updates:
                options = parse_options_field(updates['options'])
            else:
                try:
                    options = json.loads(row['options_json'])
                except json.JSONDecodeError:
                    options = []
            raw_type = normalize_question_type(updates['q_type']) if 'q_type' in updates else row['q_type']
            q_type = _infer_question_type(raw_type, options, answer)
            if q_type == 'completion':
                options = []
            explanation = str(updates.get('explanation', row['explanation']) or '').strip()
            settings = self._load_settings_unlocked(conn)
            q_norm = normalize_text(question, settings, is_option=False)
            o_norm = [normalize_text(o, settings, is_option=True) for o in options]
            fp = _compute_fingerprint(q_type, q_norm, o_norm)
            now = _now_iso()
            conn.execute('''
                UPDATE entries
                SET question = ?, question_norm = ?, options_json = ?, options_norm_json = ?,
                    answer = ?, q_type = ?, explanation = ?, fingerprint = ?, updated_at = ?
                WHERE id = ?
            ''', (
                question, q_norm,
                json.dumps(options, ensure_ascii=False),
                json.dumps(o_norm, ensure_ascii=False),
                answer, q_type, explanation, fp, now, entry_id,
            ))
            conn.execute('UPDATE banks SET updated_at = ? WHERE id = ?', (now, row['bank_id']))
            self._invalidate_cache()
            updated_row = conn.execute(
                'SELECT e.*, b.name AS bank_name FROM entries e JOIN banks b ON b.id = e.bank_id WHERE e.id = ?',
                (entry_id,),
            ).fetchone()
            return self._serialize_entry(updated_row)

    def delete_entry(self, entry_id: int) -> bool:
        with self._lock, closing(self._connect()) as conn, conn:
            cur = conn.execute('DELETE FROM entries WHERE id = ?', (entry_id,))
            self._invalidate_cache()
            return cur.rowcount > 0

    def export_bank(self, bank_id: int) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
        bank = self.get_bank(bank_id)
        if not bank:
            raise KeyError('题库不存在。')
        with self._lock, closing(self._connect()) as conn:
            rows = conn.execute('''
                SELECT e.*, b.name AS bank_name
                FROM entries e JOIN banks b ON b.id = e.bank_id
                WHERE e.bank_id = ?
                ORDER BY e.id ASC
            ''', (bank_id,)).fetchall()
            return bank, [self._serialize_entry(row) for row in rows]

    def _evaluate_entry(
        self,
        entry: Dict[str, Any],
        query_raw: str,
        q_norm: str,
        q_core_norm: str,
        q_tfidf_vec: Dict[str, float],
        q_tfidf_norm: float,
        query_options: Sequence[str],
        query_opt_norms: Sequence[str],
        q_type: str,
        settings: Dict[str, Any],
        *,
        override_q_threshold: Optional[float] = None,
        override_o_threshold: Optional[float] = None,
        q_score_override: Optional[float] = None,
    ) -> Dict[str, Any]:
        q_threshold = (
            override_q_threshold if override_q_threshold is not None
            else (entry['bank_q_threshold'] if entry['bank_q_threshold'] is not None else settings['question_match_threshold'])
        )
        o_threshold = (
            override_o_threshold if override_o_threshold is not None
            else (entry['bank_o_threshold'] if entry['bank_o_threshold'] is not None else settings['option_match_threshold'])
        )
        match_logic = settings.get('match_logic', 'and')
        strict_guards = bool(settings.get('enable_strict_guards', True))
        allow_relax = bool(settings.get('allow_unique_answer_relax', True))

        if q_score_override is not None:
            seq_score = q_score_override
            core_score = q_score_override
            tfidf_score = q_score_override
            q_score = q_score_override
        else:
            seq_score = _sequence_similarity(q_norm, entry['question_norm'])
            core_score = _sequence_similarity(q_core_norm, entry['question_core_norm']) if (
                q_core_norm != q_norm or entry['question_core_norm'] != entry['question_norm']
            ) else seq_score
            tfidf_score = _cosine_similarity_sparse(
                q_tfidf_vec, q_tfidf_norm, entry['tfidf_vec'], entry['tfidf_norm'],
            )
            blended_score = 0.55 * seq_score + 0.45 * tfidf_score
            q_score = max(seq_score, core_score, blended_score)

        guard_ok = True
        guard_reason = ''
        if strict_guards:
            guard_ok, guard_reason = _check_critical_mismatch(
                query_raw, q_norm, entry['question'], entry['question_norm'],
            )

        if match_logic == 'question_only':
            option_score: Optional[float] = None
            bank_to_query: Dict[int, int] = {}
            if query_opt_norms and entry['options_norm']:
                option_score, bank_to_query = _match_options_score(query_opt_norms, entry['options_norm'])
        else:
            option_score, bank_to_query = _match_options_score(query_opt_norms, entry['options_norm'])

        match_mode = 'standard'
        reject_reason = ''
        if strict_guards and not guard_ok:
            passed = False
            reject_reason = f'硬约束拦截：{guard_reason}'
        elif match_logic == 'question_only':
            passed = q_score >= q_threshold
            if not passed:
                reject_reason = f'题目相似度 {q_score:.1f}% 低于阈值 {q_threshold:g}%'
        elif match_logic == 'or':
            if option_score is None:
                passed = q_score >= q_threshold
                if not passed:
                    reject_reason = f'题目相似度 {q_score:.1f}% 低于阈值 {q_threshold:g}%'
            else:
                passed = (q_score >= q_threshold) or (option_score >= o_threshold)
                if not passed:
                    reject_reason = (
                        f'题目 {q_score:.1f}%（<{q_threshold:g}%）且选项 {option_score:.1f}%（<{o_threshold:g}%）均未达阈值'
                    )
        else:  # and
            if q_score < q_threshold:
                passed = False
                reject_reason = f'题目相似度 {q_score:.1f}% 低于阈值 {q_threshold:g}%'
            elif option_score is not None and option_score < o_threshold:
                passed = False
                reject_reason = f'选项相似度 {option_score:.1f}% 低于阈值 {o_threshold:g}%'
            else:
                passed = True

        # 干扰项放宽规则：题干高置信（>=95%）且硬约束通过，且题库答案文本在当前选项中唯一精确出现
        if (
            not passed and allow_relax and guard_ok and match_logic == 'and'
            and option_score is not None and option_score < o_threshold
            and max(seq_score, core_score) >= max(95.0, q_threshold)
            and q_type in ('single',) and entry['options'] and query_options
        ):
            translated = _translate_bank_answer_text(entry)
            trans_norm = normalize_text(translated, settings, is_option=True)
            if (
                translated and not IMAGE_PLACEHOLDER_PATTERN.search(translated)
                and len(trans_norm) >= 2
                and trans_norm not in (POSITIVE_JUDGEMENT_TOKENS | NEGATIVE_JUDGEMENT_TOKENS)
            ):
                exact_matches = [idx for idx, q_opt_norm in enumerate(query_opt_norms) if q_opt_norm == trans_norm]
                if len(exact_matches) == 1:
                    passed = True
                    match_mode = 'unique_answer_relax'
                    reject_reason = ''
                    resolved_answer = query_options[exact_matches[0]]
                    combined = (0.65 * q_score + 0.35 * option_score)
                    return {
                        'entry_id': entry['id'],
                        'bank_id': entry['bank_id'],
                        'bank_name': entry['bank_name'],
                        'bank_priority': entry['bank_priority'],
                        'question': entry['question'],
                        'options': entry['options'],
                        'q_type': entry['q_type'],
                        'bank_answer': entry['answer'],
                        'resolved_answer': resolved_answer,
                        'explanation': entry['explanation'],
                        'question_score': round(q_score, 2),
                        'seq_score': round(seq_score, 2),
                        'core_score': round(core_score, 2),
                        'tfidf_score': round(tfidf_score, 2),
                        'option_score': round(option_score, 2),
                        'combined_score': round(combined, 2),
                        'question_threshold': float(q_threshold),
                        'option_threshold': float(o_threshold),
                        'guard_ok': guard_ok,
                        'guard_reason': guard_reason,
                        'match_mode': match_mode,
                        'passed': True,
                        'reject_reason': '',
                    }

        resolved_answer: Optional[str] = None
        if passed:
            resolved_answer, map_error = _resolve_bank_answer(
                entry, q_type, query_options, query_opt_norms, bank_to_query, settings,
            )
            if resolved_answer is None:
                passed = False
                reject_reason = map_error or '答案无法安全映射'

        combined = (0.65 * q_score + 0.35 * option_score) if option_score is not None else q_score
        return {
            'entry_id': entry['id'],
            'bank_id': entry['bank_id'],
            'bank_name': entry['bank_name'],
            'bank_priority': entry['bank_priority'],
            'question': entry['question'],
            'options': entry['options'],
            'q_type': entry['q_type'],
            'bank_answer': entry['answer'],
            'resolved_answer': resolved_answer,
            'explanation': entry['explanation'],
            'question_score': round(q_score, 2),
            'seq_score': round(seq_score, 2),
            'core_score': round(core_score, 2),
            'tfidf_score': round(tfidf_score, 2),
            'option_score': round(option_score, 2) if option_score is not None else None,
            'combined_score': round(combined, 2),
            'question_threshold': float(q_threshold),
            'option_threshold': float(o_threshold),
            'guard_ok': guard_ok,
            'guard_reason': guard_reason,
            'match_mode': match_mode,
            'passed': passed,
            'reject_reason': reject_reason,
        }

    def _record_hit(self, entry_id: int, bank_id: int) -> None:
        try:
            with self._lock, closing(self._connect()) as conn, conn:
                conn.execute('UPDATE entries SET hit_count = hit_count + 1 WHERE id = ?', (entry_id,))
                conn.execute('UPDATE banks SET match_count = match_count + 1 WHERE id = ?', (bank_id,))
        except sqlite3.Error:
            pass

    def match_question(
        self,
        question: str,
        options: Optional[Sequence[str]] = None,
        q_type: str = 'unknown',
        *,
        has_images: bool = False,
        record_hit: bool = True,
        ignore_enabled: bool = False,
        bank_id: Optional[int] = None,
        override_settings: Optional[Dict[str, Any]] = None,
        top_k: int = 5,
    ) -> Dict[str, Any]:
        """匹配题目并返回最佳命中结果与候选详情。"""
        with self._lock:
            self._ensure_cache_unlocked()
            settings = dict(self._cached_settings)
            entries = self._cached_entries
            exact_index = self._exact_index
            tfidf_idf = self._tfidf_idf
            tfidf_inverted = self._tfidf_inverted

        override_q_th: Optional[float] = None
        override_o_th: Optional[float] = None
        if override_settings:
            settings = _validate_settings(override_settings, settings)
            if 'question_match_threshold' in override_settings:
                override_q_th = settings['question_match_threshold']
            if 'option_match_threshold' in override_settings:
                override_o_th = settings['option_match_threshold']

        if not ignore_enabled and not settings.get('enabled', True):
            return {'matched': False, 'best_match': None, 'best_candidate': None, 'candidates': [], 'reason': '用户题库匹配已停用'}

        if not ignore_enabled and has_images and settings.get('skip_image_questions', True):
            return {'matched': False, 'best_match': None, 'best_candidate': None, 'candidates': [], 'reason': '含图片题目已配置为直接请求 AI'}

        if not entries:
            return {'matched': False, 'best_match': None, 'best_candidate': None, 'candidates': [], 'reason': '暂无启用的题库记录'}

        query_options = _drop_standalone_option_labels(options or [], settings)
        if q_type == 'completion':
            query_options = []
        q_norm = normalize_text(question, settings, is_option=False)
        if not q_norm:
            return {'matched': False, 'best_match': None, 'best_candidate': None, 'candidates': [], 'reason': '题目标准化后为空'}

        q_core_norm = normalize_text(_strip_parenthetical_notes(question), settings, is_option=False)
        if len(q_core_norm) < 4:
            q_core_norm = q_norm
        q_tfidf_counts = _tokenize_for_tfidf(q_norm)
        q_tfidf_vec, q_tfidf_norm = _tfidf_vector_and_norm(q_tfidf_counts, tfidf_idf)
        query_opt_norms = [normalize_text(opt, settings, is_option=True) for opt in query_options]
        collect_candidates = (not record_hit) or (top_k > 0)

        # 快速路径：检查所有题目文本完全一致的条目
        exact_hits = [
            e for e in exact_index.get(q_norm, ())
            if (bank_id is None or e['bank_id'] == bank_id) and _is_type_compatible(q_type, e['q_type'])
        ]
        exact_ids = {e['id'] for e in exact_hits}
        best_passed: Optional[Dict[str, Any]] = None
        top_candidates: List[Dict[str, Any]] = []

        def consider(result: Dict[str, Any]) -> None:
            nonlocal best_passed
            if result['passed']:
                rank = (result['combined_score'], result['question_score'], result['bank_priority'], -result['entry_id'])
                if best_passed is None or rank > (
                    best_passed['combined_score'], best_passed['question_score'], best_passed['bank_priority'], -best_passed['entry_id']
                ):
                    best_passed = result
            if collect_candidates:
                top_candidates.append(result)

        for entry in exact_hits:
            res = self._evaluate_entry(
                entry, question, q_norm, q_core_norm, q_tfidf_vec, q_tfidf_norm,
                query_options, query_opt_norms, q_type, settings,
                override_q_threshold=override_q_th, override_o_threshold=override_o_th,
                q_score_override=100.0,
            )
            consider(res)

        # 精确命中且已经 100% 匹配（且无选项或选项也 100%）时直接返回（仅正式答题路径）
        if (
            record_hit and best_passed is not None
            and best_passed['question_score'] == 100.0
            and (best_passed['option_score'] is None or best_passed['option_score'] == 100.0)
        ):
            self._record_hit(best_passed['entry_id'], best_passed['bank_id'])
            return {
                'matched': True,
                'best_match': best_passed,
                'best_candidate': best_passed,
                'candidates': [best_passed],
                'reason': '',
            }

        # 利用倒排索引收集至少共享 1 个 bigram/词元的候选；全库较小时也能完整覆盖
        candidate_indices: set[int] = set()
        for tok in q_tfidf_vec:
            for idx in tfidf_inverted.get(tok, ()):
                candidate_indices.add(idx)
        if not candidate_indices and len(entries) <= 2000:
            candidate_indices = set(range(len(entries)))

        for idx in candidate_indices:
            entry = entries[idx]
            if entry['id'] in exact_ids:
                continue
            if bank_id is not None and entry['bank_id'] != bank_id:
                continue
            if not _is_type_compatible(q_type, entry['q_type']):
                continue

            res = self._evaluate_entry(
                entry, question, q_norm, q_core_norm, q_tfidf_vec, q_tfidf_norm,
                query_options, query_opt_norms, q_type, settings,
                override_q_threshold=override_q_th, override_o_threshold=override_o_th,
            )
            consider(res)

        top_candidates.sort(
            key=lambda item: (1 if item['passed'] else 0, item['combined_score'], item['question_score'], item['bank_priority']),
            reverse=True,
        )
        trimmed = top_candidates[:top_k] if top_k > 0 else []
        best_candidate = best_passed or (trimmed[0] if trimmed else None)

        if best_passed is not None:
            if record_hit:
                self._record_hit(best_passed['entry_id'], best_passed['bank_id'])
            return {
                'matched': True,
                'best_match': best_passed,
                'best_candidate': best_passed,
                'candidates': trimmed,
                'reason': '',
            }

        reason = best_candidate['reject_reason'] if best_candidate else '未找到同题型候选题目'
        return {
            'matched': False,
            'best_match': None,
            'best_candidate': best_candidate,
            'candidates': trimmed,
            'reason': reason,
        }

    def find_rag_references(
        self,
        question: str,
        options: Optional[Sequence[str]] = None,
        q_type: str = 'unknown',
        *,
        has_images: bool = False,
        bank_id: Optional[int] = None,
        ignore_enabled: bool = False,
        max_k: Optional[int] = None,
        min_score: Optional[float] = None,
    ) -> List[Dict[str, Any]]:
        """检索可用于 AI Prompt 辅助的 Top-K 相似参考题（自动跳过不可用图片链接答案）。"""
        with self._lock:
            self._ensure_cache_unlocked()
            settings = dict(self._cached_settings)
            entries = self._cached_entries
            tfidf_idf = self._tfidf_idf
            tfidf_inverted = self._tfidf_inverted

        if not ignore_enabled:
            if not settings.get('enabled', True) or not settings.get('rag_enabled', True):
                return []
            if has_images and settings.get('skip_image_questions', True):
                return []
        if not entries:
            return []

        q_norm = normalize_text(question, settings, is_option=False)
        if not q_norm:
            return []
        q_core_norm = normalize_text(_strip_parenthetical_notes(question), settings, is_option=False)
        if len(q_core_norm) < 4:
            q_core_norm = q_norm
        q_tfidf_vec, q_tfidf_norm = _tfidf_vector_and_norm(_tokenize_for_tfidf(q_norm), tfidf_idf)
        query_options = _drop_standalone_option_labels(options or [], settings)
        query_opt_norms = [normalize_text(opt, settings, is_option=True) for opt in query_options]

        effective_k = max(1, min(5, int(max_k if max_k is not None else settings.get('rag_top_k', 3))))
        effective_min = float(min_score if min_score is not None else settings.get('rag_min_score', 40.0))

        # 使用倒排索引召回共享词元的候选
        candidate_indices: set[int] = set()
        for tok in q_tfidf_vec:
            for idx in tfidf_inverted.get(tok, ()):
                candidate_indices.add(idx)

        scored: List[Tuple[float, Dict[str, Any]]] = []
        for idx in candidate_indices:
            entry = entries[idx]
            if bank_id is not None and entry['bank_id'] != bank_id:
                continue
            if not _is_type_compatible(q_type, entry['q_type']):
                continue

            # 跳过答案本身是不可解析图片 URL 的条目
            answer_text = _translate_bank_answer_text(entry)
            if not answer_text or IMAGE_PLACEHOLDER_PATTERN.search(answer_text):
                continue

            tfidf_score = _cosine_similarity_sparse(
                q_tfidf_vec, q_tfidf_norm, entry['tfidf_vec'], entry['tfidf_norm'],
            )
            if tfidf_score < effective_min * 0.45:
                continue
            seq_score = _sequence_similarity(q_norm, entry['question_norm'])
            core_score = _sequence_similarity(q_core_norm, entry['question_core_norm']) if (
                q_core_norm != q_norm or entry['question_core_norm'] != entry['question_norm']
            ) else seq_score
            rag_score = 0.65 * tfidf_score + 0.35 * max(seq_score, core_score)

            if query_opt_norms and entry['options_norm']:
                opt_score, _ = _match_options_score(query_opt_norms, entry['options_norm'])
                if opt_score is not None:
                    rag_score = 0.85 * rag_score + 0.15 * opt_score

            if rag_score < effective_min:
                continue

            guard_ok, guard_reason = _check_critical_mismatch(
                question, q_norm, entry['question'], entry['question_norm'],
            )
            clean_opts = [opt for opt in entry['options'] if not IMAGE_PLACEHOLDER_PATTERN.search(str(opt))]
            scored.append((rag_score, {
                'entry_id': entry['id'],
                'bank_id': entry['bank_id'],
                'bank_name': entry['bank_name'],
                'q_type': entry['q_type'],
                'question': entry['question'],
                'options': clean_opts,
                'raw_answer': entry['answer'],
                'answer_text': answer_text,
                'explanation': entry['explanation'],
                'score': round(rag_score, 1),
                'tfidf_score': round(tfidf_score, 1),
                'seq_score': round(max(seq_score, core_score), 1),
                'guard_warning': '' if guard_ok else guard_reason,
            }))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in scored[:effective_k]]
