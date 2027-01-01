#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OCS脚本智能答题API - 多模型支持版本

这是一个功能完整的在线课程系统(OCS)智能答题API服务，提供以下核心功能：

核心特性：
    - 多模型支持：DeepSeek、豆包(Doubao)等多个大语言模型
    - 智能模型选择：根据题目类型（文本/图片）自动选择最合适的模型
    - 思考模式：支持深度推理模式，提高复杂题目的准确率
    - 安全认证：基于密钥的访问控制和限流保护
    - 完整的API：答题、配置管理、数据统计、CSV日志等
    - Web界面：Vue3前端 + 可视化数据分析

支持的题型：
    - 单选题 (single)
    - 多选题 (multiple)
    - 判断题 (judgement)
    - 填空题 (completion)

技术栈：
    - Flask: Web框架
    - OpenAI SDK: 统一的AI模型调用接口
    - httpx: 高性能HTTP客户端
    - CSV: 答题记录持久化

作者：开源项目
版本：v3.3.1
许可：MIT License
"""

# ==================== 标准库导入 ====================
import os
import re
import time
import csv
import base64
import copy
import secrets
import hashlib
import io
import json
import logging
import math
import mimetypes
import sqlite3
import struct
import tempfile
import zlib
from contextlib import closing
from datetime import datetime, timedelta
from functools import wraps
from collections import Counter
from ipaddress import ip_address
from pathlib import Path
from threading import RLock
from typing import List, Dict, Any, Optional, Tuple
from urllib.parse import urlsplit, urlunsplit

# ==================== 第三方库导入 ====================
from flask import Flask, g, request, jsonify, make_response, redirect, send_from_directory
from flask_cors import CORS
from openai import Omit, OpenAI
from dotenv import load_dotenv
from werkzeug.security import check_password_hash, generate_password_hash
from question_bank import (
    DEFAULT_QUESTION_BANK_FILE,
    QUESTION_TYPE_LABELS as BANK_QUESTION_TYPE_LABELS,
    STANDALONE_OPTION_LABEL_PATTERN,
    QuestionBankManager,
    parse_question_bank_file,
)

ENV_FILE = Path(os.getenv('OCS_ENV_FILE', '.env')).resolve()
load_dotenv(ENV_FILE)

# ==================== 配置区域 ====================
# 所有配置项都从环境变量读取，支持通过.env文件或系统环境变量设置
# 配置优先级：系统环境变量 > .env文件 > 默认值

# -------------------- 预设迁移来源配置 --------------------
# 这些模型字段仅用于首次把旧 .env 配置迁移到内置预设，运行时不再直接读取它们答题
DEEPSEEK_API_KEY = os.getenv('DEEPSEEK_API_KEY', '')
DEEPSEEK_BASE_URL = os.getenv('DEEPSEEK_BASE_URL', 'https://api.deepseek.com')

DOUBAO_API_KEY = os.getenv('DOUBAO_API_KEY', '')
DOUBAO_BASE_URL = os.getenv('DOUBAO_BASE_URL', 'https://ark.cn-beijing.volces.com/api/v3')
DOUBAO_MODEL = os.getenv('DOUBAO_MODEL', 'doubao-seed-1-6-251015')

# -------------------- 内置预设配置 --------------------
BUILTIN_PRESET_BOOTSTRAP_VERSION = 1
PRESET_DEEPSEEK_V4_FLASH = 'preset_deepseek_v4_flash'
PRESET_DEEPSEEK_V4_PRO = 'preset_deepseek_v4_pro'
PRESET_DOUBAO = 'preset_doubao'
BUILTIN_PRESET_IDS = (
    PRESET_DEEPSEEK_V4_FLASH,
    PRESET_DEEPSEEK_V4_PRO,
    PRESET_DOUBAO,
)
LEGACY_PRESET_ID_MAP = {
    'system_deepseek': PRESET_DEEPSEEK_V4_FLASH,
    'system_deepseek_chat': PRESET_DEEPSEEK_V4_FLASH,
    'system_deepseek_reasoner': PRESET_DEEPSEEK_V4_PRO,
    'system_doubao': PRESET_DOUBAO,
}

# -------------------- 思考模式配置 --------------------
# 思考模式使用深度推理提高复杂题目的准确率
# 适合多选题、逻辑推理题等需要仔细分析的场景
ENABLE_REASONING = os.getenv('ENABLE_REASONING', 'false').lower() == 'true'
REASONING_EFFORT = os.getenv('REASONING_EFFORT', 'medium')  # low, medium, high
AUTO_REASONING_FOR_MULTIPLE = os.getenv('AUTO_REASONING_FOR_MULTIPLE', 'true').lower() == 'true'
AUTO_REASONING_FOR_IMAGES = os.getenv('AUTO_REASONING_FOR_IMAGES', 'true').lower() == 'true'  # 带图片题目自动启用深度思考

# -------------------- 网络配置 --------------------
# 支持HTTP代理、超时控制和自动重试
HTTP_PROXY = os.getenv('HTTP_PROXY', '')
HTTPS_PROXY = os.getenv('HTTPS_PROXY', '')
TIMEOUT = float(os.getenv('TIMEOUT', '1200.0'))  # 请求超时时间（秒）
MAX_RETRIES = int(os.getenv('MAX_RETRIES', '3'))  # 最大重试次数

# -------------------- 服务配置 --------------------
# Flask服务器的监听地址和端口
HOST = os.getenv('HOST', '0.0.0.0')
PORT = int(os.getenv('PORT', 5000))
DEBUG = os.getenv('DEBUG', 'False').lower() == 'true'

# -------------------- 安全配置 --------------------
# 访问控制和限流配置，防止未授权访问和滥用
SECRET_KEY_FILE = os.getenv('SECRET_KEY_FILE', '.secret_key')  # 密钥文件路径
RATE_LIMIT_ATTEMPTS = int(os.getenv('RATE_LIMIT_ATTEMPTS', '5'))  # 允许的连续错误次数
RATE_LIMIT_WINDOW = int(os.getenv('RATE_LIMIT_WINDOW', '300'))  # 限流时间窗口（秒）
CONFIG_EDITABLE_KEYS = (
    'ENABLE_REASONING',
    'REASONING_EFFORT',
    'AUTO_REASONING_FOR_MULTIPLE',
    'AUTO_REASONING_FOR_IMAGES',
    'HTTP_PROXY',
    'HTTPS_PROXY',
    'TIMEOUT',
    'MAX_RETRIES',
    'HOST',
    'PORT',
    'DEBUG',
    'CSV_LOG_FILE',
    'LOG_LEVEL',
)
MODEL_API_COMPAT_OPENAI = 'openai_compat'
MODEL_API_RESPONSES = 'responses'
MODEL_API_CHAT = 'chat_completions'
MODEL_API_ANTHROPIC = 'anthropic_messages'
MODEL_API_GEMINI = 'gemini_generate_content'
MODEL_API_PROTOCOLS = (
    MODEL_API_COMPAT_OPENAI, MODEL_API_CHAT, MODEL_API_RESPONSES, MODEL_API_ANTHROPIC, MODEL_API_GEMINI,
)
NATIVE_MODEL_DEFAULTS = {
    MODEL_API_ANTHROPIC: ('anthropic', 'https://api.anthropic.com/v1'),
    MODEL_API_GEMINI: ('google', 'https://generativelanguage.googleapis.com/v1beta'),
}
PROVIDER_CONNECTION_FIELDS = ('provider', 'base_url', 'api_protocol', 'api_key')
PROVIDER_HOST_NAMES = {
    'api.deepseek.com': 'DeepSeek',
    'dashscope.aliyuncs.com': '阿里云百炼',
    'ark.cn-beijing.volces.com': '火山方舟',
    'api.siliconflow.cn': '硅基流动',
    'api.moonshot.cn': 'Kimi（月之暗面）',
    'api.openai.com': 'OpenAI',
    'api.anthropic.com': 'Anthropic',
    'generativelanguage.googleapis.com': 'Google Gemini',
}


def provider_has_credentials(provider):
    return not provider.get('auth_required', True) or bool(provider.get('api_key'))


def model_is_available(model):
    return bool(model and model.get('enabled', True) and model.get('provider_enabled')
                and model.get('base_url') and provider_has_credentials(model))


def catalog_model_name(name, protocol):
    return name.removeprefix('models/') if protocol == MODEL_API_GEMINI else name

# ==================== 配置区域结束 ====================

# ==================== 常量定义 ====================
# HTTP状态码
HTTP_OK = 200
HTTP_BAD_REQUEST = 400
HTTP_UNAUTHORIZED = 401
HTTP_FORBIDDEN = 403
HTTP_NOT_FOUND = 404
HTTP_TOO_MANY_REQUESTS = 429
HTTP_SERVER_ERROR = 500
HTTP_SERVICE_UNAVAILABLE = 503
SERVICE_VERSION = '3.3.1'

# CSV文件列名（用于确保一致性）
CSV_HEADERS = [
    '时间戳', '题型', '题目', '选项', '原始回答', '思考过程', 
    '处理后答案', 'AI耗时(秒)', '总耗时(秒)', '模型', '思考模式',
    '输入Token', '输出Token', '总Token', '费用(元)', '提供商', '图文记录ID'
]
answer_log_lock = RLock()

# 题型映射常量
QUESTION_TYPE_SINGLE = 'single'
QUESTION_TYPE_MULTIPLE = 'multiple'
QUESTION_TYPE_COMPLETION = 'completion'
QUESTION_TYPE_JUDGEMENT = 'judgement'

# 模型提供商常量
PROVIDER_DEEPSEEK = 'deepseek'
PROVIDER_DOUBAO = 'doubao'

# 配置日志（必须在SecurityManager之前初始化）
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)
REQUEST_TRACE_LOG_FILE = os.getenv('REQUEST_TRACE_LOG_FILE', 'ocs_request_trace.log')
MAX_ANSWER_BODY = 48 * 1024 * 1024


def write_file_atomically(path, content: str, *, newline=None) -> None:
    path = Path(path)
    with tempfile.NamedTemporaryFile('w', encoding='utf-8', newline=newline, dir=path.parent, delete=False) as temp:
        temp_path = Path(temp.name)
        try:
            temp.write(content)
        except BaseException:
            temp.close()
            temp_path.unlink(missing_ok=True)
            raise
    try:
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def http_url(value: str):
    """Parse an HTTP(S) URL without credentials or a fragment."""
    if not isinstance(value, str) or any(char.isspace() for char in value):
        return None
    try:
        url = urlsplit(value)
        _ = url.port
    except ValueError:
        return None
    if url.scheme in {'http', 'https'} and url.hostname and url.username is None and not url.fragment:
        return url
    return None


def summarize_trace_payload(value):
    if isinstance(value, dict):
        return {key: summarize_trace_payload(item) for key, item in value.items()}
    if isinstance(value, list):
        return [summarize_trace_payload(item) for item in value]
    if isinstance(value, str) and value.startswith('data:'):
        return f'[图片数据，{len(value)} 字符]'
    return value


def write_request_trace(event: str, request_id: str, payload: Dict[str, Any]) -> None:
    """将搜题请求追踪信息写入独立日志文件，便于排查脚本传参与顺序问题。"""
    trace_record = {
        "timestamp": datetime.now().isoformat(),
        "event": event,
        "request_id": request_id,
        "payload": summarize_trace_payload(payload)
    }

    try:
        with open(REQUEST_TRACE_LOG_FILE, 'a', encoding='utf-8') as f:
            f.write(json.dumps(trace_record, ensure_ascii=False) + '\n')
    except Exception as e:
        logger.warning(f"写入请求追踪日志失败[{request_id}]: {str(e)}")


def summarize_messages_for_trace(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """将多模态 messages 压缩为可读预览，避免日志里塞入大段 base64。"""
    summarized = []
    for message in messages or []:
        content = message.get("content")
        if isinstance(content, str):
            summarized.append({
                "role": message.get("role"),
                "content": content
            })
            continue

        compact_content = []
        for item in content or []:
            item_type = item.get("type")
            if item_type in {"text", "input_text"}:
                compact_content.append({
                    "type": "text",
                    "text": item.get("text", "")
                })
            elif item_type in {"image_url", "input_image"}:
                image_url = item.get("image_url", "")
                if isinstance(image_url, dict):
                    image_url = image_url.get("url", "")
                compact_content.append({
                    "type": "image_url",
                    "preview": summarize_trace_payload(image_url)
                })
        summarized.append({
            "role": message.get("role"),
            "content": compact_content
        })
    return summarized


def build_http_client_kwargs(timeout: Optional[float] = None, follow_redirects: bool = False) -> Dict[str, Any]:
    """统一构造 httpx.Client 参数，确保正式调用、测试连接、图片下载共用网络配置。"""
    client_kwargs: Dict[str, Any] = {
        'timeout': TIMEOUT if timeout is None else timeout,
        'follow_redirects': follow_redirects,
        'trust_env': True
    }

    proxy_url = HTTPS_PROXY or HTTP_PROXY
    if proxy_url:
        client_kwargs['proxy'] = proxy_url

    return client_kwargs


def create_http_client(timeout: Optional[float] = None, follow_redirects: bool = False):
    """创建统一网络配置的 httpx.Client。"""
    import httpx

    return httpx.Client(**build_http_client_kwargs(timeout=timeout, follow_redirects=follow_redirects))


def validate_config_updates(config_data: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """校验可编辑配置，避免写入会导致重启失败的非法值。"""
    for key, value in config_data.items():
        if value is not None and (not isinstance(value, (str, bool, int, float)) or re.search(r'[\r\n\x00]', str(value))):
            return False, f"{key} 的值无效"

    for key, parser, check in (
        ('TIMEOUT', float, lambda value: math.isfinite(value) and value > 0),
        ('MAX_RETRIES', int, lambda value: value >= 0),
        ('PORT', int, lambda value: 1 <= value <= 65535),
    ):
        if key not in config_data:
            continue
        try:
            if check(parser(config_data[key])):
                continue
        except (TypeError, ValueError):
            pass
        return False, f"{key} 的值无效"

    bool_keys = {
        'ENABLE_REASONING',
        'AUTO_REASONING_FOR_MULTIPLE',
        'AUTO_REASONING_FOR_IMAGES',
        'DEBUG',
    }
    for key in bool_keys:
        if key not in config_data:
            continue
        value = str(config_data.get(key, '')).strip().lower()
        if value not in {'true', 'false'}:
            return False, f"{key} 仅支持 true 或 false"

    return True, None


# 需要重启才能生效的配置项（绑定监听端口 / Flask 启动参数，运行中无法热更新）
CONFIG_RESTART_REQUIRED_KEYS = ('HOST', 'PORT', 'DEBUG')


def reload_runtime_config():
    """从当前环境变量重新加载运行时配置，使设置无需重启脚本即可生效。

    答题相关参数（思考模式、AI 参数、网络/代理、日志级别等）均为模块级全局变量，
    且在每次请求时读取，因此重新赋值后下一次答题立即采用新配置。
    HOST/PORT/DEBUG 绑定在服务启动阶段，运行中无法更改，不在此处重载。
    """
    global ENABLE_REASONING, REASONING_EFFORT
    global AUTO_REASONING_FOR_MULTIPLE, AUTO_REASONING_FOR_IMAGES
    global HTTP_PROXY, HTTPS_PROXY, TIMEOUT, MAX_RETRIES

    try:
        ENABLE_REASONING = os.getenv('ENABLE_REASONING', 'false').lower() == 'true'
        REASONING_EFFORT = os.getenv('REASONING_EFFORT', 'medium')
        AUTO_REASONING_FOR_MULTIPLE = os.getenv('AUTO_REASONING_FOR_MULTIPLE', 'true').lower() == 'true'
        AUTO_REASONING_FOR_IMAGES = os.getenv('AUTO_REASONING_FOR_IMAGES', 'true').lower() == 'true'

        HTTP_PROXY = os.getenv('HTTP_PROXY', '')
        HTTPS_PROXY = os.getenv('HTTPS_PROXY', '')
        TIMEOUT = float(os.getenv('TIMEOUT', '1200.0'))
        MAX_RETRIES = int(os.getenv('MAX_RETRIES', '3'))
    except (ValueError, TypeError) as e:
        # 单个数值解析失败时保留旧值，避免整个进程因一次错误输入而异常
        logger.error(f"❌ 热重载运行时配置时数值解析失败，已保留旧配置: {e}")

    # 日志级别可即时调整
    log_level_name = os.getenv('LOG_LEVEL', 'INFO').upper()
    log_level = getattr(logging, log_level_name, logging.INFO)
    logging.getLogger().setLevel(log_level)

    logger.info("✅ 运行时配置已热重载（无需重启即可生效）")


# ==================== 自定义模型管理 ====================

class CustomModelManager:
    """以供应商保存连接配置，以模型 ID 保存能力与题型路由。"""
    
    def __init__(self, config_file: str = 'custom_models.json'):
        """初始化自定义模型管理器"""
        self.config_file = config_file
        self.lock = RLock()
        self.providers = {}
        self.models = {}
        self.metadata = {
            'builtin_presets_bootstrap_version': 0
        }
        self.question_type_models = {
            'single': {'models': [], 'enable_reasoning': False},
            'multiple': {'models': [], 'enable_reasoning': True},
            'judgement': {'models': [], 'enable_reasoning': False},
            'completion': {'models': [], 'enable_reasoning': False},
            'image': {'models': [], 'enable_reasoning': False}
        }
        self._load_config()
    
    def _load_config(self):
        """从文件加载配置"""
        if os.path.exists(self.config_file):
            try:
                with open(self.config_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self.providers = data.get('providers', {})
                    self.models = data.get('models', {})
                    self.metadata = data.get('metadata', self.metadata)
                    self.question_type_models = data.get('question_type_models', self.question_type_models)
                    state_changed = self._normalize_loaded_state()
                if not self.metadata:
                    self.metadata = {'builtin_presets_bootstrap_version': 0}
                if state_changed:
                    self._save_config()
                logger.info("已加载 %s 个供应商、%s 个模型", len(self.providers), len(self.models))
            except Exception as e:
                logger.error(f"❌ 加载自定义模型配置失败: {e}")
        else:
            logger.info("📝 未找到自定义模型配置文件，将使用空配置")
    
    def _save_config(self):
        """保存配置到文件"""
        try:
            data = {
                'providers': self.providers,
                'models': self.models,
                'metadata': self.metadata,
                'question_type_models': self.question_type_models,
                'version': '2.0',
                'updated_at': datetime.now().isoformat()
            }
            write_file_atomically(self.config_file, json.dumps(data, indent=2, ensure_ascii=False))
            logger.info(f"✅ 自定义模型配置已保存")
            return True
        except Exception as e:
            logger.error(f"❌ 保存自定义模型配置失败: {e}")
            return False

    def _normalize_loaded_state(self) -> bool:
        """规范化已加载的模型和题型映射结构。"""
        changed = False
        normalized_models = {}
        for model_id, model_config in self.models.items():
            if not isinstance(model_config, dict):
                changed = True
                continue

            normalized_config = model_config.copy()
            if 'is_builtin' not in normalized_config:
                normalized_config['is_builtin'] = bool(normalized_config.get('is_system', False))
            normalized_config.pop('is_system', None)
            normalized_config.setdefault('is_multimodal', False)
            normalized_config.pop('temperature', None)
            normalized_config.pop('top_p', None)
            if type(normalized_config.get('max_tokens')) is not int or normalized_config['max_tokens'] < 1:
                normalized_config.pop('max_tokens', None)
            provider = self.providers.get(normalized_config.get('provider_id'), {})
            base = http_url(normalized_config.get('base_url') or provider.get('base_url', ''))
            if (
                model_id == PRESET_DEEPSEEK_V4_FLASH
                and base and base.hostname == 'api.deepseek.com'
                and normalized_config.get('model_name') == 'deepseek-v4-flash'
            ):
                normalized_config['model_name'] = 'deepseek-flash'
                normalized_config['name'] = (
                    'DeepSeek Flash' if normalized_config.get('name') == 'DeepSeek V4 Flash'
                    else normalized_config.get('name', 'DeepSeek Flash')
                )
                normalized_config['is_multimodal'] = True
                if normalized_config.get('max_tokens') == 500:
                    normalized_config.pop('max_tokens')
            normalized_config.setdefault('supports_reasoning', False)
            normalized_config.setdefault('reasoning_param_name', 'reasoning_effort')
            normalized_config.setdefault('reasoning_param_value', 'medium')
            normalized_config.setdefault('enabled', True)
            normalized_config = self._separate_legacy_connection(normalized_config)
            if normalized_config != model_config:
                changed = True
            normalized_models[model_id] = normalized_config

        if normalized_models != self.models:
            changed = True
        self.models = normalized_models
        normalized_mappings = self._normalize_question_type_mappings(self.question_type_models)
        if normalized_mappings != self.question_type_models:
            changed = True
        self.question_type_models = normalized_mappings

        if self._sanitize_question_type_mappings():
            changed = True

        return changed

    def _separate_legacy_connection(self, model):
        if 'provider_id' in model:
            return {field: value for field, value in model.items() if field not in PROVIDER_CONNECTION_FIELDS}

        protocol = model.get('api_protocol', MODEL_API_COMPAT_OPENAI)
        default_provider, default_url = NATIVE_MODEL_DEFAULTS.get(protocol, ('openai', ''))
        base_url = model.get('base_url') or default_url
        connection = {
            'provider': model.get('provider') or default_provider,
            'api_protocol': protocol,
            'base_url': base_url.rstrip('/') if isinstance(base_url, str) else '',
            'api_key': model.get('api_key') or '',
        }
        for provider_id, provider in self.providers.items():
            if (provider.get('enabled', True) and provider.get('auth_required', True)
                    and all(provider.get(field) == value for field, value in connection.items())):
                break
        else:
            base = http_url(connection['base_url'])
            host = base.hostname if base else ''
            label = PROVIDER_HOST_NAMES.get(host, host or connection['provider'])
            labels = {provider['name'] for provider in self.providers.values()}
            name, suffix = label, 2
            while name in labels:
                name = f'{label} ({suffix})'
                suffix += 1
            provider_id = 'provider_' + secrets.token_hex(8)
            self.providers[provider_id] = {**connection, 'name': name, 'enabled': True, 'auth_required': True}
        return {'provider_id': provider_id, **{
            field: value for field, value in model.items() if field not in PROVIDER_CONNECTION_FIELDS
        }}

    def save_provider(self, provider_id, config):
        previous = self.providers.get(provider_id)
        self.providers[provider_id] = config
        if self._save_config():
            return True
        if previous is None:
            del self.providers[provider_id]
        else:
            self.providers[provider_id] = previous
        return False

    def delete_provider(self, provider_id):
        previous = self.providers.pop(provider_id)
        if self._save_config():
            return True
        self.providers[provider_id] = previous
        return False

    def _normalize_question_type_mappings(self, mappings: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
        """统一题型映射为字典格式。"""
        normalized = {
            'single': {'models': [], 'enable_reasoning': False},
            'multiple': {'models': [], 'enable_reasoning': True},
            'judgement': {'models': [], 'enable_reasoning': False},
            'completion': {'models': [], 'enable_reasoning': False},
            'image': {'models': [], 'enable_reasoning': False}
        }

        for question_type, default_config in normalized.items():
            config = mappings.get(question_type, default_config) if isinstance(mappings, dict) else default_config
            if isinstance(config, dict):
                normalized[question_type] = {
                    'models': [str(model_id) for model_id in config.get('models', []) if model_id],
                    'enable_reasoning': bool(config.get('enable_reasoning', default_config['enable_reasoning']))
                }
            elif isinstance(config, list):
                normalized[question_type] = {
                    'models': [str(model_id) for model_id in config if model_id],
                    'enable_reasoning': default_config['enable_reasoning']
                }

        return normalized

    def _remove_model_from_mappings(self, model_id: str) -> bool:
        """从所有题型映射中移除指定模型。"""
        changed = False
        for question_type, config in self.question_type_models.items():
            if isinstance(config, dict):
                current_models = config.get('models', [])
                filtered_models = [mapped_id for mapped_id in current_models if mapped_id != model_id]
                if filtered_models != current_models:
                    self.question_type_models[question_type]['models'] = filtered_models
                    changed = True
            elif isinstance(config, list):
                filtered_models = [mapped_id for mapped_id in config if mapped_id != model_id]
                if filtered_models != config:
                    self.question_type_models[question_type] = filtered_models
                    changed = True
        return changed

    def _sanitize_question_type_mappings(self) -> bool:
        """清理题型映射中的无效模型，尤其是图片题中的非多模态模型。"""
        changed = False

        for question_type, config in self.question_type_models.items():
            if not isinstance(config, dict):
                continue

            current_models = [str(model_id) for model_id in config.get('models', []) if model_id]
            sanitized_models = []
            seen = set()

            for model_id in current_models:
                model = self.models.get(model_id)
                if not model:
                    logger.warning(f"⚠️  题型 {question_type} 映射包含不存在的模型，已移除: {model_id}")
                    changed = True
                    continue

                if model_id in seen:
                    changed = True
                    continue

                if question_type == 'image' and not model.get('is_multimodal', False):
                    logger.warning(f"⚠️  图片题映射包含非多模态模型，已移除: {model_id}")
                    changed = True
                    continue

                sanitized_models.append(model_id)
                seen.add(model_id)

            if sanitized_models != current_models:
                self.question_type_models[question_type]['models'] = sanitized_models

        return changed
    
    def add_models(self, models):
        if not models:
            return True
        previous = self.models.copy()
        now = datetime.now().isoformat()
        for model_id, model in models.items():
            self.models[model_id] = {
                'is_multimodal': False, 'supports_reasoning': False,
                'reasoning_param_name': 'reasoning_effort', 'reasoning_param_value': 'medium',
                'enabled': True, 'is_builtin': False, **model, 'created_at': now, 'updated_at': now,
            }
        if self._save_config():
            return True
        self.models = previous
        return False
    
    def update_model(self, model_id: str, model_config: Dict[str, Any]) -> Tuple[bool, str]:
        """更新模型配置"""
        if model_id not in self.models:
            return False, f"模型不存在: {model_id}"

        previous_model = copy.deepcopy(self.models[model_id])
        previous_mappings = copy.deepcopy(self.question_type_models)

        # 更新配置
        model_config['updated_at'] = datetime.now().isoformat()
        # 保留创建时间和内置预设标记
        model_config['created_at'] = self.models[model_id].get('created_at', datetime.now().isoformat())
        model_config['is_builtin'] = self.models[model_id].get('is_builtin', False)
        model_config.pop('is_system', None)
        
        self.models[model_id] = {**self.models[model_id], **model_config}
        self._sanitize_question_type_mappings()
        
        if self._save_config():
            logger.info(f"✅ 已更新模型: {model_id}")
            return True, "模型更新成功"
        else:
            self.models[model_id] = previous_model
            self.question_type_models = previous_mappings
            return False, "保存配置失败"
    
    def delete_model(self, model_id: str) -> Tuple[bool, str]:
        """删除模型"""
        if model_id not in self.models:
            return False, f"模型不存在: {model_id}"

        previous_models = copy.deepcopy(self.models)
        previous_mappings = copy.deepcopy(self.question_type_models)

        # 从题型映射中移除
        self._remove_model_from_mappings(model_id)
        
        # 删除模型
        model_name = self.models[model_id].get('name', model_id)
        del self.models[model_id]
        
        if self._save_config():
            logger.info(f"✅ 已删除模型: {model_id} - {model_name}")
            return True, "模型删除成功"
        else:
            self.models = previous_models
            self.question_type_models = previous_mappings
            return False, "保存配置失败"
    
    def get_model(self, model_id: str) -> Optional[Dict[str, Any]]:
        """为运行时和旧接口解析共享的供应商配置。"""
        with self.lock:
            model = self.models.get(model_id)
            if model is None:
                return None
            provider = self.providers.get(model.get('provider_id'), {})
            return {
                **model, **{field: provider.get(field, '') for field in PROVIDER_CONNECTION_FIELDS},
                'provider_name': provider.get('name', ''),
                'provider_enabled': provider.get('enabled', True) if provider else False,
                'auth_required': provider.get('auth_required', True),
            }
    
    def get_all_models(self, enabled_only: bool = False) -> Dict[str, Dict[str, Any]]:
        """获取所有模型配置"""
        with self.lock:
            resolved = {model_id: self.get_model(model_id) for model_id in self.models}
            if enabled_only:
                return {model_id: model for model_id, model in resolved.items()
                        if model.get('enabled', True) and model['provider_enabled']}
            return resolved
    
    def set_question_type_models(self, question_type: str, model_ids: List[str], enable_reasoning: bool = None) -> Tuple[bool, str]:
        """
        设置题型使用的模型列表和思考模式配置
        
        Args:
            question_type: 题型（single/multiple/judgement/completion/image）
            model_ids: 模型ID列表（按优先级排序）
            enable_reasoning: 是否启用思考模式（None表示不修改现有配置）
        """
        if question_type not in self.question_type_models:
            return False, f"无效的题型: {question_type}"

        previous_mappings = copy.deepcopy(self.question_type_models)
        filtered_model_ids = []
        removed_non_multimodal = []
        seen = set()

        # 验证所有模型ID是否存在，并对图片题自动过滤非多模态模型
        for model_id in model_ids:
            if model_id not in self.models:
                return False, f"模型不存在: {model_id}"

            if model_id in seen:
                continue

            if question_type == 'image' and not self.models[model_id].get('is_multimodal', False):
                removed_non_multimodal.append(model_id)
                continue

            filtered_model_ids.append(model_id)
            seen.add(model_id)

        # 保持字典结构
        if isinstance(self.question_type_models[question_type], dict):
            self.question_type_models[question_type]['models'] = filtered_model_ids
            if enable_reasoning is not None:
                self.question_type_models[question_type]['enable_reasoning'] = enable_reasoning
        else:
            # 兼容旧格式：从列表转换为字典
            self.question_type_models[question_type] = {
                'models': filtered_model_ids,
                'enable_reasoning': enable_reasoning if enable_reasoning is not None else False
            }
        
        if self._save_config():
            logger.info(f"✅ 已设置 {question_type} 题型的模型列表和思考配置")
            if removed_non_multimodal:
                return True, f"设置成功，已自动移除 {len(removed_non_multimodal)} 个非多模态模型"
            return True, "设置成功"
        else:
            self.question_type_models = previous_mappings
            return False, "保存配置失败"

    def set_question_type_mappings(self, mappings: Dict[str, Any]) -> Tuple[bool, str]:
        """一次校验并保存多个题型的模型路由。"""
        if not isinstance(mappings, dict) or not mappings:
            return False, "mappings 必须是非空对象"

        with self.lock:
            previous_mappings = copy.deepcopy(self.question_type_models)
            updated_mappings = copy.deepcopy(self.question_type_models)

            for question_type, config in mappings.items():
                if question_type not in updated_mappings:
                    return False, f"无效的题型: {question_type}"
                if not isinstance(config, dict):
                    return False, f"{question_type} 配置必须是对象"

                model_ids = config.get('model_ids', config.get('models', []))
                if not isinstance(model_ids, list) or not all(isinstance(model_id, str) for model_id in model_ids):
                    return False, f"{question_type} 的 model_ids 必须是字符串数组"

                enable_reasoning = config.get('enable_reasoning')
                if enable_reasoning is not None and type(enable_reasoning) is not bool:
                    return False, f"{question_type} 的 enable_reasoning 必须是布尔值"

                filtered_model_ids = []
                seen = set()
                for model_id in model_ids:
                    if model_id not in self.models:
                        return False, f"模型不存在: {model_id}"
                    if model_id in seen:
                        continue
                    if question_type == 'image' and not self.models[model_id].get('is_multimodal', False):
                        continue
                    filtered_model_ids.append(model_id)
                    seen.add(model_id)

                updated_mappings[question_type] = {
                    'models': filtered_model_ids,
                    'enable_reasoning': (
                        enable_reasoning if enable_reasoning is not None
                        else updated_mappings[question_type].get('enable_reasoning', False)
                    ),
                }

            self.question_type_models = updated_mappings
            if self._save_config():
                logger.info("✅ 已批量更新 %s 个题型路由", len(mappings))
                return True, "全部题型路由已保存"

            self.question_type_models = previous_mappings
            return False, "保存配置失败"
    
    def get_question_type_models(self, question_type: str) -> List[str]:
        """获取题型使用的模型列表"""
        with self.lock:
            return self.question_type_models.get(question_type, {}).get('models', []).copy()
    
    def get_question_type_reasoning(self, question_type: str) -> bool:
        """获取题型的思考模式配置"""
        config = self.question_type_models.get(question_type, {})
        if isinstance(config, dict):
            return config.get('enable_reasoning', False)
        return False
    
    def get_best_model_for_question(self, question_type: str, has_images: bool = False) -> Optional[str]:
        """
        为题目选择最佳模型
        
        Args:
            question_type: 题型
            has_images: 是否包含图片
        
        Returns:
            模型ID或None
        """
        return next(iter(self.get_available_model_ids_for_question(question_type, has_images)), None)

    def get_available_model_ids_for_question(self, question_type: str, has_images: bool = False) -> List[str]:
        """获取指定题目的可用模型列表，保留优先级与图片题回退顺序。"""
        candidate_ids = []
        seen = set()

        def append_models(model_ids: List[str], require_multimodal: bool = False):
            for model_id in model_ids:
                if model_id in seen:
                    continue
                model = self.get_model(model_id)
                if not model_is_available(model):
                    continue
                if require_multimodal and not model.get('is_multimodal', False):
                    continue
                candidate_ids.append(model_id)
                seen.add(model_id)

        if has_images:
            append_models(self.get_question_type_models('image'), require_multimodal=True)

        append_models(self.get_question_type_models(question_type), require_multimodal=has_images)
        return candidate_ids

    def has_available_multimodal_model(self) -> bool:
        """是否存在启用中的多模态模型。"""
        return any(
            model_is_available(model) and model.get('is_multimodal', False)
            for model in self.get_all_models().values()
        )

    def get_runtime_summary(self) -> Dict[str, Any]:
        """返回当前运行时模型概览。"""
        with self.lock:
            return self._runtime_summary()

    def _runtime_summary(self):
        enabled_models = [model for model in self.get_all_models().values() if model_is_available(model)]
        mapped_types = {}
        ready_types = []

        for question_type in self.question_type_models:
            has_images = question_type == 'image'
            model_ids = self.get_available_model_ids_for_question(question_type, has_images=has_images)
            mapped_types[question_type] = model_ids
            if model_ids:
                ready_types.append(question_type)

        can_answer_any = bool(ready_types)
        if not self.models:
            init_error = "未配置任何模型，请到供应商页面添加模型"
        elif not enabled_models:
            init_error = "没有可用模型，请检查供应商连接和模型状态"
        elif not can_answer_any:
            init_error = "未为任何题型配置可用模型，请到模型管理页设置题型映射"
        else:
            init_error = None

        return {
            'provider_count': len(self.providers),
            'configured_provider_count': sum(
                bool(provider.get('enabled', True) and provider.get('base_url') and provider_has_credentials(provider))
                for provider in self.providers.values()
            ),
            'model_count': len(self.models),
            'enabled_model_count': len(enabled_models),
            'mapped_question_types': mapped_types,
            'ready_question_types': ready_types,
            'has_multimodal_model': self.has_available_multimodal_model(),
            'can_answer_any': can_answer_any,
            'init_error': init_error
        }

# 全局自定义模型管理器
custom_model_manager = CustomModelManager(os.getenv('OCS_MODELS_FILE', 'custom_models.json'))

def build_builtin_preset_config(
    preset_id: str,
    source_config: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """创建内置预设配置，优先复用迁移来源中的密钥和基础URL。"""
    source_config = source_config or {}

    if preset_id == PRESET_DEEPSEEK_V4_FLASH:
        api_key = source_config.get('api_key', DEEPSEEK_API_KEY)
        base_url = source_config.get('base_url', DEEPSEEK_BASE_URL)
        parsed_url = http_url(base_url)
        official = parsed_url and parsed_url.hostname == 'api.deepseek.com'
        config = {
            'name': 'DeepSeek Flash',
            'provider': 'openai',
            'api_key': api_key,
            'base_url': base_url,
            'model_name': 'deepseek-flash' if official else 'deepseek-v4-flash',
            'is_multimodal': bool(official),
            'supports_reasoning': True,
            'reasoning_param_name': source_config.get('reasoning_param_name', 'reasoning_effort'),
            'reasoning_param_value': source_config.get('reasoning_param_value', REASONING_EFFORT),
            'api_protocol': source_config.get('api_protocol', MODEL_API_COMPAT_OPENAI),
            'enabled': bool(api_key),
            'is_builtin': True
        }
    elif preset_id == PRESET_DEEPSEEK_V4_PRO:
        api_key = source_config.get('api_key', DEEPSEEK_API_KEY)
        config = {
            'name': 'DeepSeek V4 Pro',
            'provider': 'openai',
            'api_key': api_key,
            'base_url': source_config.get('base_url', DEEPSEEK_BASE_URL),
            'model_name': 'deepseek-v4-pro',
            'is_multimodal': False,
            'supports_reasoning': True,
            'reasoning_param_name': source_config.get('reasoning_param_name', 'reasoning_effort'),
            'reasoning_param_value': source_config.get('reasoning_param_value', REASONING_EFFORT),
            'api_protocol': source_config.get('api_protocol', MODEL_API_COMPAT_OPENAI),
            'enabled': bool(api_key),
            'is_builtin': True
        }
    else:
        api_key = source_config.get('api_key', DOUBAO_API_KEY)
        config = {
            'name': 'Doubao',
            'provider': 'openai',
            'api_key': api_key,
            'base_url': source_config.get('base_url', DOUBAO_BASE_URL),
            'model_name': source_config.get('model_name', DOUBAO_MODEL),
            'is_multimodal': True,
            'supports_reasoning': True,
            'reasoning_param_name': source_config.get('reasoning_param_name', 'reasoning_effort'),
            'reasoning_param_value': source_config.get('reasoning_param_value', REASONING_EFFORT),
            'api_protocol': source_config.get('api_protocol', MODEL_API_COMPAT_OPENAI),
            'enabled': bool(api_key),
            'is_builtin': True
        }

    if source_config.get('max_tokens'):
        config['max_tokens'] = source_config['max_tokens']
    return config


def bootstrap_builtin_presets():
    """首次导入 .env 凭据，保留已保存的模型标识和路由。"""
    manager = custom_model_manager
    current_version = int(manager.metadata.get('builtin_presets_bootstrap_version', 0) or 0)
    if current_version >= BUILTIN_PRESET_BOOTSTRAP_VERSION:
        return

    existing_presets = {preset_id: preset_id for preset_id in BUILTIN_PRESET_IDS if preset_id in manager.models}
    for legacy_id, preset_id in LEGACY_PRESET_ID_MAP.items():
        if legacy_id in manager.models:
            existing_presets.setdefault(preset_id, legacy_id)

    added = {}
    for preset_id in BUILTIN_PRESET_IDS:
        if preset_id in existing_presets:
            continue

        preset_config = build_builtin_preset_config(preset_id)
        if not preset_config['api_key']:
            continue
        preset_config['created_at'] = datetime.now().isoformat()
        preset_config['updated_at'] = datetime.now().isoformat()
        added[preset_id] = manager._separate_legacy_connection(preset_config)
    manager.models.update(added)

    default_mappings = {
        'single': [PRESET_DEEPSEEK_V4_FLASH],
        'multiple': [PRESET_DEEPSEEK_V4_PRO, PRESET_DEEPSEEK_V4_FLASH],
        'judgement': [PRESET_DEEPSEEK_V4_FLASH],
        'completion': [PRESET_DEEPSEEK_V4_FLASH],
        'image': [PRESET_DEEPSEEK_V4_FLASH, PRESET_DOUBAO]
    }

    for question_type, default_ids in default_mappings.items():
        if not added or manager.get_question_type_models(question_type):
            continue

        available_ids = []
        for model_id in default_ids:
            model = manager.get_model(model_id)
            if not model or not model.get('enabled', True):
                continue
            if question_type == 'image' and not model.get('is_multimodal', False):
                continue
            available_ids.append(model_id)

        if available_ids:
            manager.question_type_models[question_type]['models'] = available_ids
            changed = True

    manager.metadata['builtin_presets_bootstrap_version'] = BUILTIN_PRESET_BOOTSTRAP_VERSION
    manager.metadata['builtin_presets_bootstrapped_at'] = datetime.now().isoformat()
    if manager._save_config():
        logger.info("✅ 已完成内置预设初始化/迁移")


try:
    bootstrap_builtin_presets()
except Exception as e:
    logger.warning(f"内置预设初始化失败: {e}")

# ==================== 安全认证系统 ====================

DEFAULT_ANSWER_TOKEN_ID = 'default'


class SecurityManager:
    """Persist separate credentials for the dashboard and the answer endpoint."""

    def __init__(self, key_file=SECRET_KEY_FILE):
        self.key_file = Path(key_file)
        self.lock = RLock()
        self.failed_attempts = {}
        self.credentials = {}
        self.legacy_generated = False
        if self.key_file.exists():
            self.credentials = json.loads(self.key_file.read_text(encoding='utf-8'))
            had_raw_key = bool(self.credentials.pop('raw_key', None))
            if had_raw_key:
                self.credentials['legacy_generated'] = True
            legacy_answer_hash = self.credentials.pop('answer_key_hash', None)
            if legacy_answer_hash:
                tokens = self.credentials.setdefault('answer_tokens', {})
                tokens.setdefault(DEFAULT_ANSWER_TOKEN_ID, self.new_answer_token('原有答题令牌', legacy_answer_hash))
            if had_raw_key or legacy_answer_hash:
                self._save(self.credentials)
            self.legacy_generated = bool(self.credentials.get('legacy_generated'))

        bootstrap_token = os.getenv('OCS_ADMIN_TOKEN', '')
        if bootstrap_token and self.setup_required:
            self.setup(bootstrap_token)

    @property
    def setup_required(self):
        return not self.credentials.get('key_hash') or self.legacy_generated

    @staticmethod
    def validate_token(token, scope):
        if scope == 'admin':
            if not isinstance(token, str) or not 8 <= len(token) <= 256 or not token.strip() or not token.isprintable():
                raise ValueError('管理密码需要 8 到 256 个可输入的字符')
            return
        if not isinstance(token, str) or not re.fullmatch(r'[!-~]{16,256}', token):
            raise ValueError('答题令牌需要 16 到 256 个字符，可用字母、数字和英文符号')

    def _save(self, credentials):
        write_file_atomically(self.key_file, json.dumps(credentials, indent=2))

    @property
    def answer_tokens(self):
        return self.credentials.get('answer_tokens', {})

    def has_active_answer_tokens(self):
        return any(record['enabled'] for record in self.answer_tokens.values())

    @staticmethod
    def new_answer_token(name, key_hash=''):
        return {
            'name': name, 'key_hash': key_hash, 'enabled': True,
            'created_at': datetime.now().astimezone().isoformat(timespec='seconds'),
            'last_used_at': None, 'requests': 0, 'successes': 0,
            'input_tokens': None, 'output_tokens': None, 'total_tokens': None,
        }

    @staticmethod
    def answer_token_usage(record):
        if 'total_tokens' in record:
            return {field: record.get(field) for field in ('input_tokens', 'output_tokens', 'total_tokens')}
        # Earlier token counters used 0 for missing usage.
        input_tokens = record.get('input_tokens') or None
        output_tokens = record.get('output_tokens') or None
        total_tokens = ((input_tokens or 0) + (output_tokens or 0)) or None
        return {'input_tokens': input_tokens, 'output_tokens': output_tokens, 'total_tokens': total_tokens}

    @staticmethod
    def public_answer_token(token_id, record):
        return {
            'id': token_id,
            **{key: value for key, value in record.items() if key != 'key_hash'},
            **SecurityManager.answer_token_usage(record),
            'failures': record['requests'] - record['successes'],
        }

    def list_answer_tokens(self):
        return [self.public_answer_token(token_id, record) for token_id, record in self.answer_tokens.items()]

    def find_answer_token(self, token, *, active_only=True):
        if not isinstance(token, str) or not re.fullmatch(r'[!-~]{16,256}', token):
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        for token_id, record in self.answer_tokens.items():
            if secrets.compare_digest(record['key_hash'], digest) and (record['enabled'] or not active_only):
                return token_id
        return None

    def _save_answer_tokens(self, tokens):
        credentials = {**self.credentials, 'answer_tokens': tokens}
        self._save(credentials)
        self.credentials = credentials

    def save_answer_token(self, updates, token_id=None, *, legacy=False):
        """Create or edit a token. Return its plaintext only when setting a new secret."""
        with self.lock:
            tokens = self.answer_tokens.copy()
            creating = token_id is None or (legacy and token_id not in tokens)
            if creating:
                token_id = token_id or secrets.token_hex(12)
                record = self.new_answer_token('默认令牌' if legacy else '')
            else:
                record = tokens[token_id].copy()

            if 'name' in updates or not record['name']:
                name = updates.get('name')
                if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60 or not name.isprintable():
                    raise ValueError('令牌名称需要 1 到 60 个字符')
                record['name'] = name.strip()
            if 'enabled' in updates:
                if type(updates['enabled']) is not bool:
                    raise ValueError('启用状态必须为布尔值')
                record['enabled'] = updates['enabled']

            secret = None
            if creating or 'token' in updates:
                secret = updates.get('token')
                if secret in (None, '') and not legacy:
                    secret = secrets.token_urlsafe(24)
                self.validate_token(secret, 'answer')
                if self.verify(secret):
                    raise ValueError('请为管理密码和答题令牌设置不同的值')
                existing_id = self.find_answer_token(secret, active_only=False)
                if existing_id is not None and existing_id != token_id:
                    raise ValueError('该令牌已被使用，请填写其他值')
                record['key_hash'] = hashlib.sha256(secret.encode()).hexdigest()

            tokens[token_id] = record
            self._save_answer_tokens(tokens)
            return self.public_answer_token(token_id, record), secret

    def delete_answer_token(self, token_id):
        with self.lock:
            tokens = self.answer_tokens.copy()
            del tokens[token_id]
            self._save_answer_tokens(tokens)

    def record_answer_usage(self, token_id, success, usage):
        with self.lock:
            tokens = self.answer_tokens.copy()
            record = tokens.get(token_id)
            if not record:
                return
            totals = self.answer_token_usage(record)
            for field, key in (
                ('input_tokens', 'prompt_tokens'), ('output_tokens', 'completion_tokens'), ('total_tokens', 'total_tokens'),
            ):
                count = usage.get(key)
                if count is not None:
                    totals[field] = (totals[field] or 0) + count
            tokens[token_id] = {
                **record,
                **totals,
                'last_used_at': datetime.now().astimezone().isoformat(timespec='seconds'),
                'requests': record['requests'] + 1,
                'successes': record['successes'] + int(success),
            }
            self._save_answer_tokens(tokens)

    def verify(self, token, scope='admin'):
        if scope == 'answer':
            return self.find_answer_token(token) is not None
        stored = self.credentials.get('key_hash')
        if not stored or not isinstance(token, str) or not 1 <= len(token) <= 256 or not token.isprintable():
            return False
        if re.fullmatch(r'[0-9a-f]{64}', stored):
            return secrets.compare_digest(hashlib.sha256(token.encode()).hexdigest(), stored)
        return check_password_hash(stored, token)

    def setup(self, token):
        with self.lock:
            if not self.setup_required:
                raise ValueError('已经设置过管理密码，请直接登录')
            self.change_token(token, 'admin')
            self.legacy_generated = False

    def change_token(self, token, scope, current_token=None):
        self.validate_token(token, scope)
        with self.lock:
            if current_token is not None and not self.verify(current_token):
                raise ValueError('当前管理密码不正确')
            if scope == 'answer':
                self.save_answer_token({'token': token}, DEFAULT_ANSWER_TOKEN_ID, legacy=True)
                return
            if self.find_answer_token(token, active_only=False) is not None:
                raise ValueError('请为管理密码和答题令牌设置不同的值')
            credentials = self.credentials.copy()
            credentials.pop('legacy_generated', None)
            credentials['key_hash'] = generate_password_hash(token)
            self._save(credentials)
            self.credentials = credentials
            self.legacy_generated = False

    def authenticate(self, token, scope):
        address = (scope, request.remote_addr)
        now = time.monotonic()
        with self.lock:
            if len(self.failed_attempts) >= 4096:
                self.failed_attempts = {
                    key: entry for key, entry in self.failed_attempts.items() if entry[1] > now
                }
                if len(self.failed_attempts) >= 4096 and address not in self.failed_attempts:
                    self.failed_attempts.pop(next(iter(self.failed_attempts)))
            failed, expires = self.failed_attempts.get(address, (0, 0))
            if now >= expires:
                failed, expires = 0, now + RATE_LIMIT_WINDOW
            if failed >= RATE_LIMIT_ATTEMPTS:
                return {"error": "验证失败次数过多，请稍后重试", "code": "RATE_LIMITED"}, HTTP_TOO_MANY_REQUESTS
            token_id = self.find_answer_token(token) if scope == 'answer' else None
            verified = token_id is not None if scope == 'answer' else self.verify(token)
            if verified:
                self.failed_attempts.pop(address, None)
                if token_id is not None:
                    g.answer_token_id = token_id
                return None
            if token:
                self.failed_attempts[address] = (failed + 1, expires)

        if not token:
            message = '请输入管理密码' if scope == 'admin' else '缺少答题令牌'
            return {"error": message, "code": "MISSING_KEY"}, HTTP_UNAUTHORIZED
        message = '管理密码不正确' if scope == 'admin' else '答题令牌无效'
        return {"error": message, "code": "INVALID_KEY"}, HTTP_FORBIDDEN


security_manager = SecurityManager()
question_bank_manager = QuestionBankManager(os.getenv('OCS_QUESTION_BANK_FILE', DEFAULT_QUESTION_BANK_FILE))


def get_request_token(scope='admin'):
    scheme, _, token = request.headers.get('Authorization', '').partition(' ')
    if scheme.lower() == 'bearer' and token:
        return token
    if scope == 'admin' and scheme.lower() == 'basic':
        credentials = request.authorization
        if credentials and credentials.username == 'admin':
            return credentials.password or ''
    return request.headers.get('X-API-Key', '')


def setup_is_local():
    """Only the dashboard on this machine can claim an unconfigured instance."""
    try:
        if request.headers.get('X-Forwarded-For') or not ip_address(request.remote_addr).is_loopback:
            return False
        host = urlsplit(f'//{request.host}').hostname
        if host != 'localhost' and not ip_address(host).is_loopback:
            return False
        origin = request.headers.get('Origin')
        return not origin or urlsplit(origin).netloc.lower() == request.host.lower()
    except (TypeError, ValueError):
        return False


def require_auth(handler=None, *, scope='admin'):
    def decorate(func):
        @wraps(func)
        def authenticated(*args, **kwargs):
            if scope == 'answer' and not security_manager.answer_tokens:
                return jsonify(success=False, error='请先在网页端设置答题令牌', code='ANSWER_AUTH_REQUIRED'), HTTP_SERVICE_UNAVAILABLE
            failure = security_manager.authenticate(get_request_token(scope), scope)
            if failure:
                body, status = failure
                return jsonify(success=False, **body), status
            return func(*args, **kwargs)
        return authenticated
    return decorate(handler) if handler is not None else decorate


app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = MAX_ANSWER_BODY
CORS(app, resources={r'/api/answer': {'origins': '*'}})


@app.after_request
def prevent_api_caching(response):
    if request.path.startswith('/api/') and request.path != '/api/health':
        response.headers['Cache-Control'] = 'no-store'
    return response


@app.after_request
def record_answer_token_usage(response):
    token_id = g.get('answer_token_id')
    if token_id is not None:
        try:
            security_manager.record_answer_usage(
                token_id, 200 <= response.status_code < 300, g.get('answer_usage', {}),
            )
        except OSError:
            logger.exception('无法保存答题令牌统计')
    return response


@app.errorhandler(413)
def request_too_large(_error):
    return jsonify(success=False, error='请求超过 48 MiB，请减少图片大小'), 413


# 题型映射
QUESTION_TYPES = {
    0: "single",
    1: "multiple",
    3: "completion",
    4: "judgement"
}


class PromptBuilder:
    """
    智能Prompt构建器：根据题型生成优化的提示词
    
    功能：
        为不同题型（单选、多选、判断、填空）生成专门优化的提示词，
        确保AI模型能够准确理解题目要求并返回正确格式的答案。
    
    设计原则：
        1. 清晰的题目类型说明
        2. 明确的回答格式要求
        3. 具体的示例演示
        4. 避免AI添加额外的解释
    """
    
    @staticmethod
    def build_prompt(question: str, options: List[str], q_type: str, use_option_labels: bool = False) -> str:
        """根据题型构建prompt"""
        
        if q_type == "single":
            return PromptBuilder._build_single_choice_prompt(question, options, use_option_labels)
        elif q_type == "multiple":
            return PromptBuilder._build_multiple_choice_prompt(question, options, use_option_labels)
        elif q_type == "judgement":
            return PromptBuilder._build_judgement_prompt(question, options)
        elif q_type == "completion":
            return PromptBuilder._build_completion_prompt(question)
        else:
            return PromptBuilder._build_default_prompt(question, options)
    
    @staticmethod
    def _build_single_choice_prompt(question: str, options: List[str], use_option_labels: bool = False) -> str:
        """构建单选题prompt"""
        options_text = "\n".join([f"{chr(65+i)}. {opt}" for i, opt in enumerate(options)])
        answer_format = """4. 回答格式：直接输出选项字母，例如 A、B、C、D
5. 如果选项是图片，必须根据图片标签选择对应字母，不要输出图片里的数值、公式或文字
6. 只输出一个字母，不要有任何解释、分析或额外文字"""
        example = """如果正确答案是 A 选项，则只输出：A"""
        if not use_option_labels:
            answer_format = """4. 回答格式：直接输出选项内容，不要包含A、B、C等标识符
5. 只输出答案内容，不要有任何解释、分析或额外文字"""
            example = """如果正确答案是选项"北京"，则只输出：北京"""
        
        return f"""你是一个专业的在线考试答题助手，请严格按照要求回答。

【题目类型】单选题（只能选择一个正确答案）

【题目】
{question}

【选项】
{options_text}

【回答要求】
1. 仔细分析题目和所有选项
2. 只选择一个最正确的答案
3. 必须从给定的选项中选择，不能自己编造
{answer_format}

【示例】
{example}

现在请回答上述题目："""

    @staticmethod
    def _build_multiple_choice_prompt(question: str, options: List[str], use_option_labels: bool = False) -> str:
        """构建多选题prompt"""
        options_text = "\n".join([f"{chr(65+i)}. {opt}" for i, opt in enumerate(options)])
        answer_format = """5. 回答格式：A#B#C（只包含选项字母，多个答案之间用井号#分隔）
6. 如果选项是图片，必须根据图片标签选择对应字母，不要输出图片里的数值、公式或文字
7. 只输出选项字母，不要有任何解释、分析或额外文字"""
        example = """如果正确答案是 A 和 C 两个选项，则输出：A#C"""
        if not use_option_labels:
            answer_format = """5. 回答格式：选项1#选项2#选项3（不要包含A、B、C等标识符）
6. 只输出答案内容，不要有任何解释、分析或额外文字"""
            example = """如果正确答案是"北京"和"上海"两个选项，则输出：北京#上海"""
        
        return f"""你是一个专业的在线考试答题助手，请严格按照要求回答。

【题目类型】多选题（可能有多个正确答案）

【题目】
{question}

【选项】
{options_text}

【回答要求】
1. 仔细分析题目，找出所有正确的选项
2. 多选题通常有2个或以上的正确答案
3. 必须从给定的选项中选择，不能自己编造
4. 多个答案之间用井号#分隔
{answer_format}

【示例】
{example}

现在请回答上述题目："""

    @staticmethod
    def _build_judgement_prompt(question: str, options: List[str]) -> str:
        """构建判断题prompt"""
        return f"""你是一个专业的在线考试答题助手，请严格按照要求回答。

【题目类型】判断题（判断对错/是否）

【题目】
{question}

【可选答案】
{chr(10).join(options) if options else "正确 / 错误"}

【回答要求】
1. 仔细分析题目陈述是否正确
2. 必须从给定的选项中选择（如：正确/错误、对/错、是/否、√/×等）
3. 只输出一个判断结果
4. 不要有任何解释、分析或额外文字

【示例】
如果题目陈述正确，且选项中有"正确"，则输出：正确

现在请判断上述题目："""

    @staticmethod
    def _build_completion_prompt(question: str) -> str:
        """构建填空题prompt"""
        return f"""你是一个专业的在线考试答题助手，请严格按照要求回答。

【题目类型】填空题

【题目】
{question}

【回答要求】
1. 仔细理解题目要求
2. 给出准确、简洁的答案
3. 如果有多个空，答案之间用井号#分隔
4. 答案要具体、准确，避免模糊表述
5. 只输出答案内容，不要有序号、解释或额外文字

【示例】
- 单空题：如果答案是"北京"，则输出：北京
- 多空题：如果答案是"氢"和"氧"，则输出：氢#氧

现在请回答上述填空题："""

    @staticmethod
    def _build_default_prompt(question: str, options: List[str]) -> str:
        """构建默认prompt"""
        options_text = "\n".join([f"- {opt}" for opt in options]) if options else "无固定选项"
        
        return f"""请回答以下问题：

【题目】
{question}

【选项】
{options_text}

【要求】
1. 给出准确的答案
2. 如果有多个答案，用#分隔
3. 只输出答案，不要解释

请回答："""


class AnswerProcessor:
    """
    答案处理器：清洗和标准化AI返回的答案
    
    策略：
        - 保守清洗：只移除明显的格式标记，避免误删正确内容
        - 优先匹配：优先使用原始答案匹配选项，再尝试清洗后匹配
        - 智能匹配：支持精确匹配、包含匹配、去标点匹配等多种方式
    
    功能：
        1. 清洗答案：移除格式标记（markdown、选项标识等）
        2. 匹配选项：将AI答案与题目选项进行智能匹配
        3. 处理特殊题型：针对判断题、多选题等进行特殊处理
    """
    
    @staticmethod
    def _clean_answer(text: str) -> str:
        """
        轻度清洗，只移除明显的格式标记
        不进行内容修改，避免误删正确答案
        """
        if not text:
            return ""
        
        # 只移除行首的常见前缀（不影响答案内容）
        text = re.sub(r'^(答案[是为：:]*|正确答案[是为：:]*|选择[：:]*)', '', text)
        text = text.strip()
        
        # 只移除markdown的格式符号（不是内容）
        text = re.sub(r'[*`_]', '', text)
        text = text.strip()
        
        # 只移除行首的选项标识（如 "A. "），但不影响答案本身
        text = re.sub(r'^[A-Z][.、)]\s*', '', text)
        text = text.strip()
        
        return text
    
    @staticmethod
    def _match_option(answer: str, option: str) -> bool:
        """
        智能匹配答案和选项
        优先精确匹配，再模糊匹配
        """
        answer = answer.strip()
        option = option.strip()
        
        if not answer or not option:
            return False
        
        # 精确匹配（忽略大小写和空格）
        if answer.lower() == option.lower():
            return True
        
        # 包含匹配
        if answer.lower() in option.lower() or option.lower() in answer.lower():
            return True
        
        # 去除标点符号后匹配
        answer_clean = re.sub(r'[。，、；：！？\s]', '', answer)
        option_clean = re.sub(r'[。，、；：！？\s]', '', option)
        if answer_clean.lower() == option_clean.lower():
            return True
        
        return False
    
    @staticmethod
    def _extract_option_indexes(answer: str, options: List[str]) -> List[int]:
        """从 A/B/C 或 Option A 这类回答中提取选项下标。"""
        if not answer or not options:
            return []

        max_label = chr(64 + min(len(options), 26))
        upper_answer = answer.upper()
        char_range = f"A-{max_label}"
        patterns = [
            rf'选项\s*([{char_range}])',
            rf'OPTION\s*([{char_range}])',
            rf'(?<![A-Z0-9])([{char_range}])(?![A-Z0-9])',
        ]

        indexes = []
        for pattern in patterns:
            for match in re.finditer(pattern, upper_answer):
                idx = ord(match.group(1)) - 65
                if 0 <= idx < len(options) and idx not in indexes:
                    indexes.append(idx)

        compact = re.sub(r'[^A-Z]', '', upper_answer)
        if not indexes and compact and all('A' <= ch <= max_label for ch in compact):
            for ch in compact:
                idx = ord(ch) - 65
                if idx not in indexes:
                    indexes.append(idx)

        return indexes

    @staticmethod
    def _option_indexes_to_answer(indexes: List[int], options: List[str]) -> str:
        return "#".join(options[idx].strip() for idx in indexes if 0 <= idx < len(options))

    @staticmethod
    def resolve_answer_for_ocs(processed_answer: str, raw_answer: str, q_type: str,
                               options: List[str], use_option_labels: bool = False) -> str:
        """
        为 OCS 脚本生成最终用于匹配的答案。

        当选项里包含图片时，OCS 实际上传给后端的 options 往往是图片 URL。
        这时模型虽然应该返回 A/B/C/D，但回传给脚本时更稳妥的做法是把字母
        再映射回对应的原始选项字符串（通常就是图片 URL），避免前端按字母
        再做二次匹配时出现错位。
        """
        if not processed_answer:
            return processed_answer

        if not use_option_labels or q_type not in {"single", "multiple"} or not options:
            return processed_answer

        indexes = AnswerProcessor._extract_option_indexes(processed_answer, options)
        if not indexes and raw_answer:
            indexes = AnswerProcessor._extract_option_indexes(raw_answer, options)

        if indexes:
            resolved = AnswerProcessor._option_indexes_to_answer(indexes, options)
            if resolved:
                return resolved

        return processed_answer

    @staticmethod
    def process_answer(raw_answer: str, q_type: str, options: List[str], use_option_labels: bool = False) -> str:
        """
        处理和清洗答案 - 保守策略，优先保留原始答案
        """
        if not raw_answer:
            return ""
        
        raw_answer = raw_answer.strip()
        
        # 根据题型处理
        if q_type == "single":
            return AnswerProcessor._process_single_choice(raw_answer, options, use_option_labels)
        elif q_type == "multiple":
            return AnswerProcessor._process_multiple_choice(raw_answer, options, use_option_labels)
        elif q_type == "judgement":
            return AnswerProcessor._process_judgement(raw_answer, options)
        elif q_type == "completion":
            # 填空题只做轻度清洗，保留原始答案
            cleaned = AnswerProcessor._clean_answer(raw_answer)
            return cleaned if cleaned else raw_answer
        else:
            # 其他题型只做轻度清洗
            cleaned = AnswerProcessor._clean_answer(raw_answer)
            return cleaned if cleaned else raw_answer
    
    @staticmethod
    def _process_single_choice(raw_answer: str, options: List[str], use_option_labels: bool = False) -> str:
        """处理单选题答案 - 优先使用原始答案匹配"""
        if not options:
            # 没有选项，只做轻度清洗
            return AnswerProcessor._clean_answer(raw_answer)

        if use_option_labels:
            indexes = AnswerProcessor._extract_option_indexes(raw_answer, options)
            if indexes:
                return chr(65 + indexes[0])
        
        # 第一步：尝试用原始答案直接匹配
        for option in options:
            if AnswerProcessor._match_option(raw_answer, option):
                return option.strip()
        
        # 第二步：轻度清洗后再匹配
        cleaned = AnswerProcessor._clean_answer(raw_answer)
        if cleaned != raw_answer:  # 如果清洗有变化
            for option in options:
                if AnswerProcessor._match_option(cleaned, option):
                    return option.strip()
        
        # 第三步：如果还是匹配不到，返回清洗后的答案
        # 这样至少保留了可能的正确答案，而不是空字符串
        return cleaned if cleaned else raw_answer
    
    @staticmethod
    def _process_multiple_choice(raw_answer: str, options: List[str], use_option_labels: bool = False) -> str:
        """处理多选题答案 - 优先使用原始答案匹配"""
        if not options:
            return AnswerProcessor._clean_answer(raw_answer)

        if use_option_labels:
            indexes = AnswerProcessor._extract_option_indexes(raw_answer, options)
            if indexes:
                return "#".join(chr(65 + idx) for idx in indexes if 0 <= idx < len(options))
        
        # 分割答案（支持多种分隔符）
        raw_answers = re.split(r'[#;；、\n]', raw_answer)
        matched_options = []
        
        # 第一步：用原始答案匹配
        for raw_ans in raw_answers:
            raw_ans = raw_ans.strip()
            if not raw_ans:
                continue
            
            for option in options:
                if AnswerProcessor._match_option(raw_ans, option):
                    option_clean = option.strip()
                    if option_clean not in matched_options:
                        matched_options.append(option_clean)
                    break
        
        # 第二步：如果匹配到了，直接返回
        if matched_options:
            return "#".join(matched_options)
        
        # 第三步：尝试清洗后再匹配
        cleaned_answers = [AnswerProcessor._clean_answer(ans) for ans in raw_answers if ans.strip()]
        for cleaned_ans in cleaned_answers:
            for option in options:
                if AnswerProcessor._match_option(cleaned_ans, option):
                    option_clean = option.strip()
                    if option_clean not in matched_options:
                        matched_options.append(option_clean)
                    break
        
        # 第四步：返回匹配结果或清洗后的原始答案
        if matched_options:
            return "#".join(matched_options)
        else:
            # 如果匹配不到，返回清洗后的答案（保留可能的正确答案）
            cleaned = AnswerProcessor._clean_answer(raw_answer)
            return cleaned if cleaned else raw_answer
    
    @staticmethod
    def _process_judgement(raw_answer: str, options: List[str]) -> str:
        """处理判断题答案 - 保守策略"""
        if not options:
            return AnswerProcessor._clean_answer(raw_answer)
        
        raw_answer_lower = raw_answer.lower()
        
        # 第一步：直接匹配选项
        for option in options:
            if AnswerProcessor._match_option(raw_answer, option):
                return option.strip()
        
        # 第二步：清洗后匹配
        cleaned = AnswerProcessor._clean_answer(raw_answer)
        if cleaned != raw_answer:
            for option in options:
                if AnswerProcessor._match_option(cleaned, option):
                    return option.strip()
        
        # 第三步：语义匹配（保守）
        # 只在不匹配的情况下才进行语义判断
        cleaned_lower = cleaned.lower()
        
        # 判断"正确"倾向
        positive_words = ['正确', '对', 'true', '√', '是', 'yes', '成立']
        negative_words = ['错误', '错', 'false', '×', '否', 'no', '不成立']
        
        has_positive = any(word in cleaned_lower for word in positive_words)
        has_negative = any(word in cleaned_lower for word in negative_words)
        
        # 只在明确有倾向且没有匹配到选项时才使用
        if has_positive and not has_negative:
            for opt in options:
                opt_lower = opt.lower()
                if any(word in opt_lower for word in positive_words):
                    return opt.strip()
            # 如果选项中没有明确的正向词，返回第一个选项（通常判断题第一个是"正确"）
            return options[0].strip() if len(options) > 0 else cleaned
        
        if has_negative and not has_positive:
            for opt in options:
                opt_lower = opt.lower()
                if any(word in opt_lower for word in negative_words):
                    return opt.strip()
            # 如果选项中没有明确的负向词，返回第二个选项（通常判断题第二个是"错误"）
            return options[1].strip() if len(options) > 1 else cleaned
        
        # 无法判断，返回清洗后的原始答案
        return cleaned if cleaned else raw_answer


IMAGE_URL_PATTERN = re.compile(
    r'https?://[^\s<>"\x27\u3000-\u9fff\uff00-\uffef]+?\.(?:jpe?g|png|gif|webp|bmp|svg)'
    r'(?:\?[^\s<>"\x27\u3000-\u9fff\uff00-\uffef]*)?(?=$|[^a-zA-Z0-9])', re.IGNORECASE
)
IMAGE_MARKER = re.compile(r'\[图片([1-9]\d{0,7})\]')
IMAGE_DATA_HEADER = re.compile(r'data:image/(?:png|jpeg|jpg|gif|webp)(?:;[^,;]+)*;base64', re.IGNORECASE)


def normalize_image_source(source: str) -> str:
    """Keep signed URLs intact and correct the MIME type of OCS image data."""
    if not isinstance(source, str):
        raise ValueError('images 中的图片必须是 URL 或 Base64 图片')
    source = source.strip()
    if source.startswith('data:'):
        header, _, encoded = source.partition(',')
        if not IMAGE_DATA_HEADER.fullmatch(header) or not encoded:
            raise ValueError('图片必须是 PNG、JPEG、GIF 或 WebP')
        try:
            raw = base64.b64decode(encoded, validate=True)
        except ValueError as error:
            raise ValueError('无效的 Base64 图片') from error

        if raw.startswith(b'\x89PNG\r\n\x1a\n'):
            media_type = 'png'
        elif raw.startswith(b'\xff\xd8\xff'):
            media_type = 'jpeg'
        elif raw.startswith((b'GIF87a', b'GIF89a')):
            media_type = 'gif'
        elif raw.startswith(b'RIFF') and raw[8:12] == b'WEBP':
            media_type = 'webp'
        else:
            raise ValueError('图片必须是 PNG、JPEG、GIF 或 WebP')
        return f'data:image/{media_type};base64,{encoded}'

    parsed = http_url(source)
    if not parsed:
        raise ValueError('图片地址必须使用 HTTP 或 HTTPS')
    host = parsed.hostname.rstrip('.')
    if host == 'localhost' or host.endswith('.localhost'):
        raise ValueError('图片 URL 必须可由模型服务访问')
    try:
        address = ip_address(host)
    except ValueError:
        pass
    else:
        if not address.is_global:
            raise ValueError('图片 URL 必须可由模型服务访问')
    return source


def collect_question_images(question, options, images, suggestion_title, suggestion_options):
    """Read OCS 5.x markers while keeping the original text for answer matching."""
    sources = [normalize_image_source(source) for source in images]
    markers = {f'[图片{index}]': source for index, source in enumerate(sources, 1)}
    prompt_question = suggestion_title.strip() if sources and suggestion_title.strip() else question
    suggested_options = [item.strip() for item in suggestion_options.splitlines()]
    prompt_options = suggested_options if sources and len(suggested_options) == len(options) else options

    def collect(text, label, is_option=False):
        for match in re.finditer(f'{IMAGE_MARKER.pattern}|{IMAGE_URL_PATTERN.pattern}', text, re.IGNORECASE):
            marker = match.group()
            if marker.startswith('[图片'):
                if marker not in markers:
                    continue
                source = markers[marker]
            else:
                parsed = http_url(marker)
                path = parsed.path.lower() if parsed else ''
                if any(part in path for part in ('/icon/', '/icons/', 'video.png', 'audio.png', 'play.png', 'pause.png')):
                    continue
                source = normalize_image_source(marker)
            yield {"url": source, "marker": marker, "label": label, "is_option": is_option}

    items = list(collect(prompt_question, '题干图片'))
    for index, option in enumerate(prompt_options):
        items.extend(collect(option, f'选项 {chr(65 + index)}', is_option=True))

    seen = {item['url'] for item in items}
    for index, source in enumerate(sources, 1):
        if source not in seen:
            items.append({"url": source, "label": f'图片 {index}', "is_option": False})
            seen.add(source)

    return prompt_question, prompt_options, items


PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'
MAX_PNG_FLATTEN_BYTES = 8 * 1024 * 1024
MAX_PNG_FLATTEN_PIXELS = 16_000_000


def _paeth_predictor(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = abs(p - a)
    pb = abs(p - b)
    pc = abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xffffffff
    return struct.pack('>I', len(data)) + chunk_type + data + struct.pack('>I', crc)


def _unfilter_png_scanlines(raw: bytes, width: int, height: int, bpp: int) -> bytearray:
    stride = width * bpp
    out = bytearray(height * stride)
    pos = 0
    for y in range(height):
        filter_type = raw[pos]
        pos += 1
        row_start = y * stride
        prev_start = row_start - stride
        if filter_type == 0:
            out[row_start:row_start + stride] = raw[pos:pos + stride]
        elif filter_type == 1:
            for x in range(stride):
                left = out[row_start + x - bpp] if x >= bpp else 0
                out[row_start + x] = (raw[pos + x] + left) & 0xff
        elif filter_type == 2:
            for x in range(stride):
                up = out[prev_start + x] if y > 0 else 0
                out[row_start + x] = (raw[pos + x] + up) & 0xff
        elif filter_type == 3:
            for x in range(stride):
                left = out[row_start + x - bpp] if x >= bpp else 0
                up = out[prev_start + x] if y > 0 else 0
                out[row_start + x] = (raw[pos + x] + ((left + up) >> 1)) & 0xff
        elif filter_type == 4:
            for x in range(stride):
                left = out[row_start + x - bpp] if x >= bpp else 0
                up = out[prev_start + x] if y > 0 else 0
                up_left = out[prev_start + x - bpp] if (y > 0 and x >= bpp) else 0
                out[row_start + x] = (raw[pos + x] + _paeth_predictor(left, up, up_left)) & 0xff
        else:
            raise ValueError(f'unsupported PNG filter: {filter_type}')
        pos += stride
    return out


def flatten_transparent_png_data_url(source: str) -> str:
    """将实际含有透明像素的 PNG Data URL 合成到纯白背景，便于视觉模型清晰识别黑字公式图。"""
    if not isinstance(source, str) or not source.startswith('data:image/png;base64,'):
        return source
    _, _, encoded = source.partition(',')
    if not encoded:
        return source
    try:
        data = base64.b64decode(encoded, validate=True)
        if not data.startswith(PNG_SIGNATURE) or len(data) > MAX_PNG_FLATTEN_BYTES:
            return source

        pos = 8
        ihdr = None
        plte = b''
        trns = b''
        idat_parts = []
        while pos + 8 <= len(data):
            length, chunk_type = struct.unpack('>I4s', data[pos:pos + 8])
            pos += 8
            if pos + length + 4 > len(data):
                return source
            chunk_data = data[pos:pos + length]
            pos += length + 4
            if chunk_type == b'IHDR' and length == 13:
                ihdr = struct.unpack('>IIBBBBB', chunk_data)
            elif chunk_type == b'PLTE':
                plte = chunk_data
            elif chunk_type == b'tRNS':
                trns = chunk_data
            elif chunk_type == b'IDAT':
                idat_parts.append(chunk_data)
            elif chunk_type == b'IEND':
                break

        if not ihdr or not idat_parts:
            return source
        width, height, bit_depth, color_type, compression, filter_method, interlace = ihdr
        if (
            width <= 0 or height <= 0 or width * height > MAX_PNG_FLATTEN_PIXELS
            or bit_depth != 8 or compression != 0 or filter_method != 0 or interlace != 0
        ):
            return source

        if color_type == 6:
            bpp = 4
        elif color_type == 4:
            bpp = 2
        elif color_type == 3:
            if not plte or not trns or not any(alpha < 255 for alpha in trns):
                return source
            bpp = 1
        elif color_type == 2:
            if len(trns) < 6:
                return source
            bpp = 3
        elif color_type == 0:
            if len(trns) < 2:
                return source
            bpp = 1
        else:
            return source

        expected_len = height * (1 + width * bpp)
        decompressor = zlib.decompressobj()
        raw = decompressor.decompress(b''.join(idat_parts), max_length=expected_len + 1)
        if len(raw) != expected_len or decompressor.unconsumed_tail:
            return source

        pixels = _unfilter_png_scanlines(raw, width, height, bpp)
        out_rows = bytearray(height * (1 + width * 3))
        has_transparency = False

        if color_type == 6:
            for y in range(height):
                src_i = y * width * 4
                dst_i = y * (1 + width * 3) + 1
                for _ in range(width):
                    r, g, b, a = pixels[src_i], pixels[src_i + 1], pixels[src_i + 2], pixels[src_i + 3]
                    if a == 255:
                        out_rows[dst_i], out_rows[dst_i + 1], out_rows[dst_i + 2] = r, g, b
                    elif a == 0:
                        has_transparency = True
                        out_rows[dst_i], out_rows[dst_i + 1], out_rows[dst_i + 2] = 255, 255, 255
                    else:
                        has_transparency = True
                        inv = 255 - a
                        out_rows[dst_i] = (r * a + 255 * inv + 127) // 255
                        out_rows[dst_i + 1] = (g * a + 255 * inv + 127) // 255
                        out_rows[dst_i + 2] = (b * a + 255 * inv + 127) // 255
                    src_i += 4
                    dst_i += 3
        elif color_type == 4:
            for y in range(height):
                src_i = y * width * 2
                dst_i = y * (1 + width * 3) + 1
                for _ in range(width):
                    gray, a = pixels[src_i], pixels[src_i + 1]
                    if a == 255:
                        v = gray
                    elif a == 0:
                        has_transparency = True
                        v = 255
                    else:
                        has_transparency = True
                        v = (gray * a + 255 * (255 - a) + 127) // 255
                    out_rows[dst_i], out_rows[dst_i + 1], out_rows[dst_i + 2] = v, v, v
                    src_i += 2
                    dst_i += 3
        elif color_type == 3:
            palette_len = len(plte) // 3
            palette_rgb = []
            for idx in range(palette_len):
                r, g, b = plte[idx * 3], plte[idx * 3 + 1], plte[idx * 3 + 2]
                a = trns[idx] if idx < len(trns) else 255
                if a == 255:
                    palette_rgb.append((r, g, b, False))
                elif a == 0:
                    palette_rgb.append((255, 255, 255, True))
                else:
                    inv = 255 - a
                    palette_rgb.append((
                        (r * a + 255 * inv + 127) // 255,
                        (g * a + 255 * inv + 127) // 255,
                        (b * a + 255 * inv + 127) // 255,
                        True,
                    ))
            for y in range(height):
                src_i = y * width
                dst_i = y * (1 + width * 3) + 1
                for _ in range(width):
                    idx = pixels[src_i]
                    if idx >= palette_len:
                        return source
                    r, g, b, is_trans = palette_rgb[idx]
                    if is_trans:
                        has_transparency = True
                    out_rows[dst_i], out_rows[dst_i + 1], out_rows[dst_i + 2] = r, g, b
                    src_i += 1
                    dst_i += 3
        elif color_type == 2:
            tr, tg, tb = struct.unpack('>HHH', trns[:6])
            for y in range(height):
                src_i = y * width * 3
                dst_i = y * (1 + width * 3) + 1
                for _ in range(width):
                    r, g, b = pixels[src_i], pixels[src_i + 1], pixels[src_i + 2]
                    if r == tr and g == tg and b == tb:
                        has_transparency = True
                        out_rows[dst_i], out_rows[dst_i + 1], out_rows[dst_i + 2] = 255, 255, 255
                    else:
                        out_rows[dst_i], out_rows[dst_i + 1], out_rows[dst_i + 2] = r, g, b
                    src_i += 3
                    dst_i += 3
        elif color_type == 0:
            tgray = struct.unpack('>H', trns[:2])[0]
            for y in range(height):
                src_i = y * width
                dst_i = y * (1 + width * 3) + 1
                for _ in range(width):
                    gray = pixels[src_i]
                    if gray == tgray:
                        has_transparency = True
                        v = 255
                    else:
                        v = gray
                    out_rows[dst_i], out_rows[dst_i + 1], out_rows[dst_i + 2] = v, v, v
                    src_i += 1
                    dst_i += 3

        if not has_transparency:
            return source

        ihdr_out = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
        idat_out = zlib.compress(bytes(out_rows), level=6)
        flattened = PNG_SIGNATURE + _png_chunk(b'IHDR', ihdr_out) + _png_chunk(b'IDAT', idat_out) + _png_chunk(b'IEND', b'')
        return 'data:image/png;base64,' + base64.b64encode(flattened).decode('ascii')
    except Exception:
        logger.debug('透明 PNG 垫白底失败，保留原图发送', exc_info=True)
        return source


def build_multimodal_messages(prompt: str, image_items=None):
    """Build Chat Completions input from inline data or provider-readable URLs."""
    if not image_items:
        return [
            {"role": "system", "content": "你是一个严谨的答题助手。根据题目和选项严格按要求输出。"},
            {"role": "user", "content": prompt},
        ]

    content = []
    markers = {item['marker']: item for item in image_items if item.get('marker')}
    used_markers = set()

    def append_text(text):
        if text.strip():
            content.append({"type": "text", "text": text.strip()})

    def append_image(item):
        content.append({"type": "image_url", "image_url": {"url": flatten_transparent_png_data_url(item["url"])}})

    for kind, value in split_image_content(prompt, markers):
        if kind == 'image':
            append_image(markers[value])
            used_markers.add(value)
        else:
            append_text(value)

    for item in image_items:
        if item.get('marker') not in used_markers:
            append_text(item['label'])
            append_image(item)

    return [
        {"role": "system", "content": "你是一个严谨的答题助手。根据题目、图片和选项严格按要求输出。"},
        {"role": "user", "content": content},
    ]


def split_image_content(text, markers):
    cursor = 0
    if markers:
        pattern = '|'.join(re.escape(marker) for marker in sorted(markers, key=len, reverse=True))
        for match in re.finditer(pattern, text):
            if match.start() > cursor:
                yield 'text', text[cursor:match.start()]
            yield 'image', match.group()
            cursor = match.end()
    if cursor < len(text):
        yield 'text', text[cursor:]


def build_answer_detail(question, options, image_items):
    """保存模型输入中的题干、选项与附图，保留每次图片出现的位置。"""
    markers = {item['marker']: item for item in image_items if item.get('marker')}
    used = set()
    sources = {}

    def image_part(url):
        index = sources.setdefault(url, len(sources))
        return {'type': 'image', 'index': index}

    def parts(text):
        result = []
        for kind, value in split_image_content(text, markers):
            if kind == 'image':
                result.append(image_part(markers[value]['url']))
                used.add(value)
            else:
                result.append({'type': 'text', 'text': value})
        return result

    detail = {'question': parts(question), 'options': [parts(option) for option in options]}
    detail['attachments'] = [
        image_part(item['url']) for item in image_items if item.get('marker') not in used
    ]
    detail['images'] = list(sources)
    return detail


def infer_provider_from_model(model_id: str, model_config: Optional[Dict[str, Any]] = None) -> str:
    """推断用于展示和计费的模型提供商。"""
    model_config = model_config or {}
    protocol = model_config.get('api_protocol')
    if protocol in (MODEL_API_ANTHROPIC, MODEL_API_GEMINI):
        return NATIVE_MODEL_DEFAULTS[protocol][0]
    model_name = str(model_config.get('model_name', '')).lower()
    base_url = str(model_config.get('base_url', '')).lower()
    model_id_lower = str(model_id).lower()

    if 'doubao' in model_name or 'volces' in base_url or 'ark.cn-beijing' in base_url or 'doubao' in model_id_lower:
        return PROVIDER_DOUBAO
    if 'deepseek' in model_name or 'api.deepseek.com' in base_url or 'deepseek' in model_id_lower:
        return PROVIDER_DEEPSEEK
    return str(model_config.get('provider', 'custom'))


def should_use_openai_responses(model_config: Dict[str, Any]) -> bool:
    """判断当前模型是否应优先使用 OpenAI 官方 Responses API。"""
    protocol = str(model_config.get('api_protocol', MODEL_API_COMPAT_OPENAI) or MODEL_API_COMPAT_OPENAI)
    if protocol == MODEL_API_RESPONSES:
        return True
    if protocol == MODEL_API_CHAT:
        return False

    base_url = str(model_config.get('base_url', '')).lower().rstrip('/')
    provider = str(model_config.get('provider', '')).lower()
    if provider != 'openai':
        return False

    return (
        base_url == 'https://api.openai.com/v1'
        or base_url == 'https://api.openai.com'
        or 'api.openai.com' in base_url
    )


def build_responses_input(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Convert messages to the Responses API content format."""
    result = []
    for message in messages:
        content = message['content']
        if isinstance(content, str):
            parts = [{"type": "input_text", "text": content}]
        else:
            parts = [
                {"type": "input_text", "text": item["text"]} if item["type"] == "text"
                else {"type": "input_image", "image_url": item["image_url"]["url"], "detail": "auto"}
                for item in content
            ]
        result.append({"role": message["role"], "content": parts})
    return result


def extract_reasoning_from_responses_api(response: Any) -> Optional[str]:
    """尽力从 OpenAI Responses API 返回中提取可展示的 reasoning 文本。"""
    if isinstance(response, str):
        return None

    output = getattr(response, 'output', None) or []
    reasoning_parts = []

    for item in output:
        item_type = getattr(item, 'type', '') or (item.get('type', '') if isinstance(item, dict) else '')
        if item_type != 'reasoning':
            continue

        summary = getattr(item, 'summary', None)
        if summary is None and isinstance(item, dict):
            summary = item.get('summary')

        for summary_item in summary or []:
            if isinstance(summary_item, dict):
                text_value = summary_item.get('text', '')
                summary_type = summary_item.get('type', '')
            else:
                text_value = getattr(summary_item, 'text', '')
                summary_type = getattr(summary_item, 'type', '')

            if summary_type in ('summary_text', 'text', 'output_text') and str(text_value).strip():
                reasoning_parts.append(str(text_value).strip())

    if reasoning_parts:
        return "\n".join(reasoning_parts).strip()

    return None


def extract_text_from_responses_api(response: Any) -> str:
    """兼容不同 SDK 版本提取 Responses API 的文本输出。"""
    if isinstance(response, str):
        return response.strip()

    output_text = getattr(response, 'output_text', None)
    if isinstance(output_text, str) and output_text.strip():
        return output_text.strip()

    output = getattr(response, 'output', None) or []
    text_parts = []
    for item in output:
        content_list = getattr(item, 'content', None) or []
        for content in content_list:
            content_type = getattr(content, 'type', '')
            if content_type in ('output_text', 'text'):
                text_value = getattr(content, 'text', None)
                if text_value:
                    text_parts.append(str(text_value))

    return "\n".join(part.strip() for part in text_parts if str(part).strip()).strip()


def extract_text_from_chat_completions(response: Any) -> str:
    """兼容不同返回格式提取 Chat Completions 文本输出。"""
    if isinstance(response, str):
        return response.strip()

    if isinstance(response, dict):
        try:
            message = response.get('choices', [{}])[0].get('message', {})
            content = message.get('content', '')
            if isinstance(content, list):
                text_parts = [
                    item.get('text', '')
                    for item in content
                    if isinstance(item, dict) and item.get('type') in ('text', 'output_text')
                ]
                return "\n".join(part.strip() for part in text_parts if str(part).strip()).strip()
            return str(content).strip()
        except Exception:
            return ''

    choices = getattr(response, 'choices', None) or []
    if not choices:
        return ''

    message = getattr(choices[0], 'message', None)
    if message is None and isinstance(choices[0], dict):
        message = choices[0].get('message')

    if isinstance(message, dict):
        content = message.get('content', '')
    else:
        content = getattr(message, 'content', '')

    if isinstance(content, list):
        text_parts = []
        for item in content:
            if isinstance(item, dict):
                if item.get('type') in ('text', 'output_text'):
                    text_parts.append(item.get('text', ''))
            else:
                item_type = getattr(item, 'type', '')
                if item_type in ('text', 'output_text'):
                    text_parts.append(getattr(item, 'text', ''))
        return "\n".join(part.strip() for part in text_parts if str(part).strip()).strip()

    return str(content or '').strip()


def extract_reasoning_from_chat_completions(response: Any) -> Optional[str]:
    """兼容不同返回格式提取 Chat Completions reasoning 文本。"""
    if isinstance(response, str):
        return None

    choices = []
    if isinstance(response, dict):
        choices = response.get('choices', []) or []
    else:
        choices = getattr(response, 'choices', None) or []

    if not choices:
        return None

    first_choice = choices[0]
    if isinstance(first_choice, dict):
        message = first_choice.get('message', {}) or {}
    else:
        message = getattr(first_choice, 'message', None)

    if message is None:
        return None

    direct_reasoning = (
        message.get('reasoning_content')
        if isinstance(message, dict)
        else getattr(message, 'reasoning_content', None)
    )
    if isinstance(direct_reasoning, str) and direct_reasoning.strip():
        return direct_reasoning.strip()

    content = message.get('content', []) if isinstance(message, dict) else getattr(message, 'content', [])
    if not isinstance(content, list):
        return None

    reasoning_parts = []
    for item in content:
        if isinstance(item, dict):
            item_type = item.get('type', '')
            if item_type in ('reasoning', 'reasoning_content'):
                text_value = item.get('text', '') or item.get('reasoning', '')
                if str(text_value).strip():
                    reasoning_parts.append(str(text_value).strip())
        else:
            item_type = getattr(item, 'type', '')
            if item_type in ('reasoning', 'reasoning_content'):
                text_value = getattr(item, 'text', '') or getattr(item, 'reasoning', '')
                if str(text_value).strip():
                    reasoning_parts.append(str(text_value).strip())

    if reasoning_parts:
        return "\n".join(reasoning_parts).strip()

    return None


def parse_token_count(value):
    if type(value) is int and value >= 0:
        return value
    if isinstance(value, str) and re.fullmatch(r'[0-9]{1,18}', value.strip()):
        return int(value)
    return None


def usage_count(usage, *fields):
    for field in fields:
        value = usage.get(field) if isinstance(usage, dict) else getattr(usage, field, None)
        count = parse_token_count(value)
        if count is not None:
            return count
    return None


def extract_usage_from_response(response: Any, *, responses=False) -> Dict[str, Optional[int]]:
    """Read the protocol's token fields, preserving missing counts and the upstream total."""
    usage = response.get('usage') if isinstance(response, dict) else getattr(response, 'usage', None)
    input_fields = ('input_tokens', 'prompt_tokens') if responses else ('prompt_tokens', 'input_tokens')
    output_fields = ('output_tokens', 'completion_tokens') if responses else ('completion_tokens', 'output_tokens')
    return model_usage(
        usage_count(usage, *input_fields), usage_count(usage, *output_fields), usage_count(usage, 'total_tokens'),
    )


class NativeModelError(RuntimeError):
    def __init__(self, status_code, message):
        self.status_code = status_code
        super().__init__(message)


def decode_model_response(response, api_key):
    try:
        data = response.json()
    except ValueError:
        raise NativeModelError(
            response.status_code if not response.is_success else 502,
            f'上游返回了无法解析的响应（HTTP {response.status_code}）',
        ) from None
    if not isinstance(data, dict):
        raise NativeModelError(502, '上游没有返回预期的 JSON 对象')
    if not response.is_success or data.get('error'):
        error = data.get('error')
        message = error.get('message') if isinstance(error, dict) else error
        message = str(message or '上游拒绝了请求')
        if api_key:
            message = message.replace(api_key, '[已隐藏]')
        message = re.sub(r'[A-Za-z0-9+/=_-]{96,}', '[数据已隐藏]', message)
        status = response.status_code if not response.is_success else 502
        raise NativeModelError(status, f'HTTP {status}：{message[:500]}')
    return data


def post_native_request(client, url, headers, payload):
    response = client.post(url, headers=headers, json=payload)
    return decode_model_response(response, headers.get('x-api-key') or headers.get('x-goog-api-key'))


def model_usage(input_tokens=None, output_tokens=None, total_tokens=None):
    if total_tokens is None and input_tokens is not None and output_tokens is not None:
        total_tokens = input_tokens + output_tokens
    return {
        'prompt_tokens': input_tokens,
        'completion_tokens': output_tokens,
        'total_tokens': total_tokens,
    }


def native_user_parts(messages):
    content = messages[1]['content']
    return [{"type": "text", "text": content}] if isinstance(content, str) else content


def split_image_data(url):
    header, _, data = url.partition(',')
    return header.removeprefix('data:').split(';', 1)[0], data


def claude_thinking(model_name, effort, limit):
    version = re.match(r'^claude-(?:opus|sonnet|haiku)-(\d+)(?:[.-](\d{1,2})(?=-|$))?', model_name.lower())
    legacy = model_name.lower().startswith(('claude-3-7-', 'claude-3.7-', 'claude-4-opus', 'claude-4-sonnet'))
    legacy = legacy or bool(version and version[1] == '4' and int(version[2] or 0) < 6)
    if legacy or effort.isdecimal():
        budget = int(effort) if effort.isdecimal() else min(
            {'low': 1024, 'high': 4096}.get(effort, 2048), limit - 1,
        )
        if not 1024 <= budget < limit:
            raise NativeModelError(400, 'Claude 的思考预算至少为 1024，且需要低于输出上限')
        return {'thinking': {'type': 'enabled', 'budget_tokens': budget}}

    result = {'thinking': {'type': 'adaptive', 'display': 'summarized'}}
    if effort in {'low', 'medium', 'high', 'xhigh', 'max'}:
        result['output_config'] = {'effort': effort}
    return result


def anthropic_api_root(base_url):
    base = base_url.rstrip('/')
    for endpoint in ('/messages', '/models'):
        if base.endswith(endpoint):
            return base.removesuffix(endpoint)
    return base if base.endswith('/v1') else base + '/v1'


def anthropic_headers(base_url, api_key):
    official_host = urlsplit(base_url).hostname == 'api.anthropic.com'
    headers = {'anthropic-version': '2026-10-21' if official_host else '2023-06-01'}
    if api_key:
        headers['x-api-key'] = api_key
    return headers


def request_claude(client, model, messages, requested_reasoning):
    base = anthropic_api_root(model['base_url'])
    headers = anthropic_headers(base, model['api_key'])
    content = []
    for part in native_user_parts(messages):
        if part['type'] == 'text':
            content.append(part)
            continue
        url = part['image_url']['url']
        if url.startswith('data:'):
            media_type, data = split_image_data(url)
            source = {'type': 'base64', 'media_type': media_type, 'data': data}
        else:
            source = {'type': 'url', 'url': url}
        content.append({'type': 'image', 'source': source})

    limit = model.get('max_tokens') or (8192 if requested_reasoning else 4096)
    payload = {
        'model': model['model_name'],
        'system': messages[0]['content'],
        'messages': [{'role': 'user', 'content': content}],
        'max_tokens': limit,
    }
    if requested_reasoning:
        effort = str(model.get('reasoning_param_value', '')).strip().lower()
        payload.update(claude_thinking(model['model_name'], effort, limit))

    response = post_native_request(client, base + '/messages', headers, payload)
    text_parts = []
    thoughts = []
    thinking_used = requested_reasoning
    for block in response.get('content') or []:
        if block.get('type') == 'text' and block.get('text'):
            text_parts.append(block['text'])
        elif block.get('type') in {'thinking', 'redacted_thinking'}:
            thinking_used = True
            if block.get('thinking'):
                thoughts.append(block['thinking'])
    usage = response.get('usage') or {}
    input_tokens = usage_count(usage, 'input_tokens')
    if input_tokens is not None:
        input_tokens += (usage_count(usage, 'cache_creation_input_tokens') or 0) + (usage_count(usage, 'cache_read_input_tokens') or 0)
    output_tokens = usage_count(usage, 'output_tokens')
    return (
        '\n'.join(thoughts) or None, '\n'.join(text_parts).strip(),
        model_usage(input_tokens, output_tokens), thinking_used,
    )


def gemini_api_root(base_url):
    base = urlsplit(base_url)
    path = re.sub(r'/models(?:/[^/]+)?$', '', base.path.rstrip('/'))
    if not re.search(r'/v\d+(?:alpha|beta)?\d*$', path):
        path += '/v1beta'
    return urlunsplit(base._replace(path=path))


def gemini_endpoint(base_url, model_name):
    model_id = model_name.removeprefix('models/')
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]*', model_id):
        raise NativeModelError(400, 'Gemini 模型标识格式无效')
    return f'{gemini_api_root(base_url)}/models/{model_id}:generateContent'


def gemini_thinking(model_name, effort):
    config = {'includeThoughts': True}
    if effort.isdecimal():
        config['thinkingBudget'] = int(effort)
    elif model_name.removeprefix('models/').startswith('gemini-2.5'):
        budget = {'minimal': 512, 'low': 1024, 'medium': 2048, 'high': 4096}.get(effort)
        if budget:
            config['thinkingBudget'] = budget
    elif effort in {'minimal', 'low', 'medium', 'high', 'xhigh'}:
        config['thinkingLevel'] = effort.upper()
    return config


def request_gemini(client, model, messages, requested_reasoning):
    parts = []
    for part in native_user_parts(messages):
        if part['type'] == 'text':
            parts.append({'text': part['text']})
            continue
        url = part['image_url']['url']
        if url.startswith('data:'):
            media_type, data = split_image_data(url)
            parts.append({'inlineData': {'mimeType': media_type, 'data': data}})
        else:
            media_type, _ = mimetypes.guess_type(urlsplit(url).path)
            file_data = {'fileUri': url}
            if media_type and media_type.startswith('image/'):
                file_data['mimeType'] = media_type
            parts.append({'fileData': file_data})
    payload = {
        'systemInstruction': {'parts': [{'text': messages[0]['content']}]},
        'contents': [{'role': 'user', 'parts': parts}],
    }
    generation = {}
    if model.get('max_tokens'):
        generation['maxOutputTokens'] = model['max_tokens']
    if requested_reasoning:
        effort = str(model.get('reasoning_param_value', '')).strip().lower()
        generation['thinkingConfig'] = gemini_thinking(model['model_name'], effort)
    if generation:
        payload['generationConfig'] = generation

    endpoint = gemini_endpoint(model['base_url'], model['model_name'])
    headers = {'x-goog-api-key': model['api_key']} if model['api_key'] else {}
    response = post_native_request(client, endpoint, headers, payload)
    candidates = response.get('candidates') or []
    candidate = candidates[0] if candidates else {}
    text_parts = []
    thoughts = []
    for part in (candidate.get('content') or {}).get('parts') or []:
        text = part.get('text')
        if text:
            (thoughts if part.get('thought') else text_parts).append(text)
    if not text_parts:
        reason = (response.get('promptFeedback') or {}).get('blockReason') or candidate.get('finishReason')
        if reason:
            raise NativeModelError(400, f'Gemini 未返回答案（{reason}）')

    usage = response.get('usageMetadata') or {}
    input_tokens = usage_count(usage, 'promptTokenCount')
    thinking_tokens = usage_count(usage, 'thoughtsTokenCount') or 0
    output_tokens = usage_count(usage, 'candidatesTokenCount')
    if output_tokens is not None:
        output_tokens += thinking_tokens
    total = usage_count(usage, 'totalTokenCount')
    thinking_used = bool(requested_reasoning or thoughts or thinking_tokens)
    return (
        '\n'.join(thoughts) or None, '\n'.join(text_parts).strip(),
        model_usage(input_tokens, output_tokens, total), thinking_used,
    )


def _responses_error_message(error_obj: Any, fallback: str = 'Responses 流式请求失败') -> str:
    if error_obj is None:
        return fallback
    if isinstance(error_obj, dict):
        return str(error_obj.get('message') or error_obj.get('code') or fallback)
    return str(getattr(error_obj, 'message', None) or getattr(error_obj, 'code', None) or fallback)


def call_responses_api_with_stream_fallback(client: OpenAI, params: Dict[str, Any]):
    """调用 OpenAI Responses API；若上游要求流式（非流式返回 400），自动以 SSE 流式重试并还原结果。"""
    try:
        response = client.responses.create(**params)
    except Exception as error:
        if getattr(error, 'status_code', None) != 400 or params.get('stream'):
            raise
        logger.info("Responses 非流式请求返回 400，尝试改用 stream=True 重试")
        stream_params = {**params, 'stream': True}
        completed_response = None
        text_deltas: List[str] = []
        reasoning_deltas: List[str] = []
        with client.responses.create(**stream_params) as stream:
            for event in stream:
                event_type = getattr(event, 'type', None)
                if event_type in ('response.completed', 'response.incomplete'):
                    completed_response = getattr(event, 'response', None)
                elif event_type == 'response.failed':
                    failed_resp = getattr(event, 'response', None)
                    raise NativeModelError(502, _responses_error_message(getattr(failed_resp, 'error', None)))
                elif event_type == 'error':
                    raise NativeModelError(502, _responses_error_message(event))
                elif event_type == 'response.output_text.delta':
                    delta = getattr(event, 'delta', '')
                    if delta:
                        text_deltas.append(delta)
                elif event_type in ('response.reasoning_summary_text.delta', 'response.reasoning_text.delta'):
                    delta = getattr(event, 'delta', '')
                    if delta:
                        reasoning_deltas.append(delta)
        if completed_response is not None:
            reasoning = extract_reasoning_from_responses_api(completed_response) or (''.join(reasoning_deltas).strip() or None)
            answer = extract_text_from_responses_api(completed_response) or ''.join(text_deltas).strip()
            return completed_response, reasoning, answer
        fallback_answer = ''.join(text_deltas).strip()
        if not fallback_answer:
            raise error
        return None, (''.join(reasoning_deltas).strip() or None), fallback_answer

    return response, extract_reasoning_from_responses_api(response), extract_text_from_responses_api(response)


def request_model(model, prompt, image_items=None, force_reasoning=False, timeout=None):
    messages = build_multimodal_messages(prompt, image_items)
    requested_reasoning = force_reasoning and model.get('supports_reasoning', False)
    protocol = model.get('api_protocol', MODEL_API_COMPAT_OPENAI)
    logger.debug("模型输入 %s: %s", model['model_name'], summarize_messages_for_trace(messages))
    if protocol in (MODEL_API_ANTHROPIC, MODEL_API_GEMINI):
        native_request = request_claude if protocol == MODEL_API_ANTHROPIC else request_gemini
        with create_http_client(timeout=timeout, follow_redirects=False) as http_client:
            return native_request(http_client, model, messages, requested_reasoning)

    use_responses = should_use_openai_responses(model)
    base = http_url(model['base_url'])
    host = base.hostname if base else ''
    params = {"model": model['model_name']}
    limit = model.get('max_tokens')
    effort = model.get('reasoning_param_value', REASONING_EFFORT)
    if use_responses:
        params["input"] = build_responses_input(messages)
        if limit:
            params["max_output_tokens"] = limit
        if requested_reasoning:
            effort = str(effort).lower()
            if effort == 'ultra':
                effort = 'xhigh'
            if effort not in {'minimal', 'low', 'medium', 'high', 'xhigh', 'max'}:
                effort = 'medium'
            params["reasoning"] = {"effort": effort}
        elif host == 'api.deepseek.com':
            params["reasoning"] = {"effort": "none"}
    else:
        params.update(messages=messages, stream=False)
        if limit:
            limit_key = 'max_completion_tokens' if host == 'api.openai.com' else 'max_tokens'
            params[limit_key] = limit
        if host == 'api.deepseek.com':
            params["extra_body"] = {"thinking": {"type": "enabled" if requested_reasoning else "disabled"}}
            if requested_reasoning:
                effort = str(effort).lower()
                params["reasoning_effort"] = effort if effort in {'low', 'high', 'max'} else 'high'
        elif requested_reasoning:
            param_name = model.get('reasoning_param_name', 'reasoning_effort')
            if param_name not in {'temperature', 'top_p', 'model', 'messages', 'stream', 'max_tokens', 'max_completion_tokens'}:
                params["extra_body"] = {param_name: effort}

    with create_http_client(timeout=timeout, follow_redirects=False) as http_client:
        api_key = model['api_key']
        if not api_key:
            params['extra_headers'] = {'Authorization': Omit()}
        client = OpenAI(api_key=api_key or 'unused', base_url=model['base_url'], http_client=http_client, max_retries=0)
        if use_responses:
            response, reasoning, answer = call_responses_api_with_stream_fallback(client, params)
        else:
            response = client.chat.completions.create(**params)
            reasoning = extract_reasoning_from_chat_completions(response)
            answer = extract_text_from_chat_completions(response)

    usage = extract_usage_from_response(response, responses=use_responses) if response is not None else model_usage()
    return reasoning, answer, usage, bool(reasoning or requested_reasoning)


def _call_custom_model(model_id: str, prompt: str, image_urls: List[str] = None,
                       force_reasoning: bool = False, image_items: List[Dict[str, str]] = None):
    model = custom_model_manager.get_model(model_id)
    if not model_is_available(model):
        return None, None, None, False

    images = (image_items or [{"url": url, "label": "题目图片"} for url in (image_urls or [])]) if model.get('is_multimodal') else None
    max_attempts = max(1, MAX_RETRIES + 1)
    for attempt in range(1, max_attempts + 1):
        try:
            return request_model(model, prompt, images, force_reasoning)
        except Exception as error:
            message = str(error)
            if model.get('api_key'):
                message = message.replace(model['api_key'], '[已隐藏]')
            logger.warning("模型 %s 调用失败（%s/%s）: %s", model_id, attempt, max_attempts, message[:1500])
            status = getattr(error, 'status_code', None)
            if status not in (None, 408, 429) and status < 500:
                break
            if attempt < max_attempts:
                time.sleep(1)

    return None, None, None, False


def check_and_fix_csv_header(csv_file: str, correct_headers: List[str]) -> bool:
    """
    检查并自动修复CSV文件的表头格式
    
    功能：
        1. 验证CSV文件的表头是否与期望的一致
        2. 如果不一致，备份原文件并自动修复
        3. 处理列数不匹配的情况（补齐或截断）
    
    Args:
        csv_file: CSV文件路径
        correct_headers: 正确的表头列表
    
    Returns:
        bool: True表示表头正确或已成功修复，False表示修复失败
    
    修复前会自动创建备份文件 (.backup)。缺失字段按列名补空。
    """
    if not os.path.exists(csv_file):
        # 文件不存在，无需修复
        return True
    
    try:
        # 读取当前表头
        with open(csv_file, 'r', newline='', encoding='utf-8-sig') as f:
            reader = csv.reader(f)
            current_headers = next(reader, None)
            if current_headers is None:
                # 空文件，无需修复
                return True
            
            # 检查表头是否正确
            if current_headers == correct_headers:
                # 表头正确，无需修复
                return True
            
            # 表头不正确，需要修复
            logger.warning(f"⚠️  CSV文件表头不正确，当前列数: {len(current_headers)}, 正确列数: {len(correct_headers)}")
            logger.info("🔧 开始自动修复CSV文件表头...")
            
            # 读取所有数据
            f.seek(0)
            reader = csv.reader(f)
            rows = list(reader)
        
        # 备份原文件
        backup_file = csv_file + '.backup'
        import shutil
        shutil.copy2(csv_file, backup_file)
        logger.info(f"📋 已备份到: {backup_file}")
        
        buffer = io.StringIO(newline='')
        writer = csv.writer(buffer, lineterminator='\n')
        writer.writerow(correct_headers)
        for row in rows[1:]:
            previous = dict(zip(current_headers, row))
            writer.writerow([previous.get(header, '') for header in correct_headers])
        write_file_atomically(csv_file, '\ufeff' + buffer.getvalue(), newline='')

        logger.info(f"✅ CSV文件表头修复完成，共处理 {len(rows) - 1} 行数据")
        return True
        
    except Exception as e:
        logger.error(f"❌ CSV文件表头修复失败: {str(e)}")
        return False


def answer_detail_database(csv_file):
    return Path(str(csv_file) + '.images.sqlite3')


def save_answer_detail(database, detail_id, detail):
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.execute('CREATE TABLE IF NOT EXISTS details (id TEXT PRIMARY KEY, content TEXT NOT NULL)')
        connection.execute('INSERT INTO details VALUES (?, ?)', (detail_id, json.dumps(detail, ensure_ascii=False)))


def save_to_csv(question: str, options: List[str], q_type: str, raw_answer: str, 
                reasoning: Optional[str], processed_answer: str, ai_time: float, 
                total_time: float, model_name: str, reasoning_used: bool,
                prompt_tokens: Optional[int] = None, completion_tokens: Optional[int] = None,
                provider: str = '', total_tokens: Optional[int] = None, detail=None):
    """
    保存答题记录到CSV文件
    
    Args:
        question: 题目
        options: 选项列表
        q_type: 题型
        raw_answer: AI原始回答
        reasoning: 思考过程（如果有）
        processed_answer: 处理后的答案
        ai_time: AI答题耗时（秒）
        total_time: 总耗时（秒）
        model_name: 模型名称
        reasoning_used: 是否使用了思考模式
        prompt_tokens: 输入token数
        completion_tokens: 输出token数
        provider: 模型提供商 (deepseek/doubao)
    """
    csv_file = os.getenv('CSV_LOG_FILE', 'ocs_answers_log.csv')
    
    try:
        cost = ''
        pricing = {'deepseek': (2.0, 3.0), 'doubao': (0.8, 2.0)}.get((provider or '').lower())
        if pricing and prompt_tokens is not None and completion_tokens is not None:
            cost = f"{(prompt_tokens * pricing[0] + completion_tokens * pricing[1]) / 1000000:.6f}"

        with answer_log_lock:
            if not check_and_fix_csv_header(csv_file, CSV_HEADERS):
                return
            path = Path(csv_file)
            needs_header = not path.exists() or path.stat().st_size == 0
            detail_id = ''
            database = answer_detail_database(path)
            if detail:
                try:
                    detail_id = secrets.token_hex(16)
                    save_answer_detail(database, detail_id, detail)
                except sqlite3.Error:
                    logger.exception("保存答题记录图片失败")
                    detail_id = ''

            try:
                with path.open('a', newline='', encoding='utf-8-sig') as stream:
                    writer = csv.writer(stream)
                    if needs_header:
                        writer.writerow(CSV_HEADERS)
                    writer.writerow([
                        datetime.now().strftime('%Y-%m-%d %H:%M:%S'), q_type, question, ' | '.join(options),
                        raw_answer, reasoning or '', processed_answer, f"{ai_time:.2f}", f"{total_time:.2f}",
                        model_name, '是' if reasoning_used else '否', prompt_tokens, completion_tokens,
                        total_tokens, cost, provider.upper() if provider else '', detail_id,
                    ])
            except OSError:
                if detail_id:
                    try:
                        with closing(sqlite3.connect(database)) as connection, connection:
                            connection.execute('DELETE FROM details WHERE id = ?', (detail_id,))
                    except sqlite3.Error:
                        logger.exception('清理未写入 CSV 的图文记录失败')
                raise
    except Exception as e:
        # CSV记录失败不影响答题流程，只记录日志
        logger.warning(f"保存CSV记录失败: {str(e)}", exc_info=True)


def append_rag_references(prompt: str, references: List[Dict[str, Any]]) -> str:
    """将题库检索到的相似参考题追加到 AI Prompt，辅助核对概念与公式。"""
    if not references:
        return prompt
    lines = [
        '',
        '---',
        '以下是本地用户题库中检索到的相似参考题（仅供核对概念与公式；题干数值、正反表述或选项可能不同，请独立审题并重新计算，严禁盲目照抄）：',
    ]
    for idx, ref in enumerate(references, 1):
        header = f"[参考{idx} | 相关度 {ref['score']:.1f}%"
        if ref.get('guard_warning'):
            header += f" | 注意：{ref['guard_warning']}"
        header += ']'
        lines.append(header)
        lines.append(f"参考题目：{ref['question']}")
        if ref.get('options'):
            lines.append('参考选项：' + ' | '.join(ref['options']))
        lines.append(f"参考答案：{ref['answer_text']}")
        if ref.get('explanation'):
            lines.append(f"参考解析：{ref['explanation']}")
    lines.append('---')
    lines.append('请严格按最上方题目要求，只输出当前题目的最终答案。')
    return prompt + '\n' + '\n'.join(lines)


@app.route('/api/answer', methods=['POST'])
@require_auth(scope='answer')
def answer_question():
    """
    核心答题API接口
    
    功能：
        1. 接收题目信息（题目、选项、题型、图片）
        2. 调用AI模型生成答案
        3. 处理和清洗答案
        4. 记录答题日志到CSV
        5. 返回OCS脚本兼容的响应格式
    
    请求格式 (JSON):
        {
            "question": "题目内容",
            "options": ["选项1", "选项2", ...],  // 或字符串格式
            "type": 0,  // 0=单选, 1=多选, 3=填空, 4=判断
            "images": ["http://..."]  // 可选，图片URL列表
        }
    
    响应格式 (JSON):
        {
            "success": true,
            "question": "题目内容",
            "answer": "处理后的答案",
            "type": "single",
            "raw_answer": "AI原始回答",
            "model": "deepseek-chat",
            "provider": "deepseek",
            "reasoning_used": false,
            "ai_time": 1.23,
            "total_time": 1.45,
            "usage": {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150},
            "ocs_format": ["题目", "答案", {...}]
        }
    
    特性：
        - 自动识别题目中的图片URL
        - 多选题自动启用思考模式
        - 图片题自动使用支持多模态的模型
        - 过滤图标类URL（video.png、icon/等）
    """
    start_time = time.time()
    request_id = datetime.now().strftime('%Y%m%d%H%M%S%f')
    
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(success=False, error='需要 JSON 请求对象'), 400

    question = data.get('question')
    if not isinstance(question, str) or not question.strip():
        return jsonify(success=False, error='题目不能为空'), 400
    question = question.strip()

    question_type = data.get('type', 'single')
    if isinstance(question_type, str):
        question_type = question_type.strip().lower()
        if question_type.isdigit() and len(question_type) < 8:
            question_type = int(question_type)
    if type(question_type) is int:
        q_type = QUESTION_TYPES.get(question_type, 'single')
    elif isinstance(question_type, str) and question_type in QUESTION_TYPES.values():
        q_type = question_type
    else:
        q_type = 'judgement' if question_type == 'judgment' else 'single'
    q_type_name = {'single': '单选题', 'multiple': '多选题', 'judgement': '判断题', 'completion': '填空题'}[q_type]

    options = data.get('options', [])
    if isinstance(options, str):
        options = [option.strip() for option in options.splitlines()]
    elif isinstance(options, list):
        options = [str(option).strip() if option is not None else '' for option in options]
    else:
        options = []
    if q_type == 'completion':
        options = []

    images = data.get('images')
    if images is None:
        images = []
    suggestion_title = data.get('suggestion_title', '')
    suggestion_options = data.get('suggestion_options', '')
    if not isinstance(images, list) or not isinstance(suggestion_title, str) or not isinstance(suggestion_options, str):
        return jsonify(success=False, error='images 需要是数组，图片占位文本需要是字符串'), 400

    # 过滤 OCS 按行拆分后残留的独立选项字母行（如 ['A.', '...', 'B.', '...']），同步裁剪 suggestion_options
    if options:
        kept_indexes = [idx for idx, opt in enumerate(options) if opt and not STANDALONE_OPTION_LABEL_PATTERN.fullmatch(opt)]
        if kept_indexes and len(kept_indexes) < len(options):
            suggested_lines = [item.strip() for item in suggestion_options.splitlines()]
            if len(suggested_lines) == len(options):
                suggestion_options = '\n'.join(suggested_lines[idx] for idx in kept_indexes)
            options = [options[idx] for idx in kept_indexes]

    try:
        prompt_question, prompt_options, image_items = collect_question_images(
            question, options, images, suggestion_title, suggestion_options,
        )
    except ValueError as error:
        return jsonify(success=False, error=str(error)), 400

    image_urls = [item['url'] for item in image_items]
    use_option_labels = q_type in ('single', 'multiple') and any(item['is_option'] for item in image_items)

    try:
        logger.info("收到 %s 请求 [%s]，包含 %s 个图片位置", q_type_name, request_id, len(image_items))
        write_request_trace("request_normalized", request_id, {
            "question_type": q_type,
            "question": question,
            "normalized_options": options,
            "image_items": image_items,
        })

        # 优先尝试用户题库匹配；达到阈值则直接返回，低于阈值直接回退至 AI
        bank_result = question_bank_manager.match_question(
            question=question,
            options=options,
            q_type=q_type,
            has_images=bool(image_items),
            record_hit=True,
            top_k=1,
        )
        if bank_result.get('matched') and bank_result.get('best_match'):
            match = bank_result['best_match']
            resolved_answer = match['resolved_answer']
            q_score = match['question_score']
            o_score = match['option_score']
            q_threshold = match['question_threshold']
            o_threshold = match['option_threshold']
            bank_name = match['bank_name']
            total_time = time.time() - start_time
            usage = model_usage()
            g.answer_usage = usage

            score_detail = f"题目相似度 {q_score:.1f}%（阈值 ≥ {q_threshold:g}%）"
            tag_score = f"题目 {q_score:.0f}%"
            tag_title = f"题目 ≥ {q_threshold:g}%"
            if o_score is not None:
                score_detail += f"，选项相似度 {o_score:.1f}%（阈值 ≥ {o_threshold:g}%）"
                tag_score += f" · 选项 {o_score:.0f}%"
                tag_title += f"，选项 ≥ {o_threshold:g}%"
            if match.get('match_mode') == 'unique_answer_relax':
                score_detail += "（题干高置信且答案唯一命中，已忽略干扰项差异）"
                tag_title += "（高置信唯一答案放宽）"
            note = f"命中用户题库「{bank_name}」：{score_detail}"
            if match.get('explanation'):
                note += f"\n解析：{match['explanation']}"

            logger.info("命中用户题库 [%s]：%s（%.3f 秒）", request_id, note.splitlines()[0], total_time)

            if question_bank_manager.get_settings().get('log_hits', True):
                save_to_csv(
                    question=question,
                    options=options,
                    q_type=q_type_name,
                    raw_answer=match['bank_answer'],
                    reasoning=note,
                    processed_answer=resolved_answer,
                    ai_time=0.0,
                    total_time=total_time,
                    model_name='用户题库',
                    reasoning_used=False,
                    prompt_tokens=None,
                    completion_tokens=None,
                    total_tokens=None,
                    provider='USER_BANK',
                    detail=build_answer_detail(prompt_question, prompt_options, image_items) if image_items else None,
                )

            tags = [
                {
                    "text": "用户题库",
                    "title": f"命中题库：{bank_name}",
                    "color": "green",
                },
                {
                    "text": tag_score,
                    "title": tag_title,
                    "color": "blue",
                },
            ]
            ocs_format = [
                question,
                resolved_answer,
                {
                    "ai": False,
                    "from_bank": True,
                    "bank_id": match['bank_id'],
                    "bank_name": bank_name,
                    "question_score": q_score,
                    "option_score": o_score,
                    "tags": tags,
                    "model": "用户题库",
                    "provider": "USER_BANK",
                    "reasoning_used": False,
                    "ai_time": 0.0,
                    "total_time": round(total_time, 4),
                    "usage": usage,
                },
            ]
            write_request_trace("question_bank_hit", request_id, {
                "question_type": q_type,
                "question": question,
                "bank_id": match['bank_id'],
                "bank_name": bank_name,
                "question_score": q_score,
                "option_score": o_score,
                "resolved_answer": resolved_answer,
            })
            return jsonify({
                "success": True,
                "source": "user_bank",
                "bank_hit": True,
                "bank_match": {
                    "bank_id": match['bank_id'],
                    "bank_name": bank_name,
                    "entry_id": match['entry_id'],
                    "question_score": q_score,
                    "option_score": o_score,
                    "question_threshold": q_threshold,
                    "option_threshold": o_threshold,
                    "explanation": match.get('explanation', ''),
                },
                "question": question,
                "answer": resolved_answer,
                "ocs_answer": resolved_answer,
                "type": q_type,
                "raw_answer": match['bank_answer'],
                "model": "用户题库",
                "provider": "USER_BANK",
                "reasoning_used": False,
                "ai_time": 0.0,
                "total_time": round(total_time, 4),
                "usage": usage,
                "ocs_format": ocs_format,
            })

        best_candidate = bank_result.get('best_candidate')
        write_request_trace("question_bank_miss", request_id, {
            "reason": bank_result.get('reason', ''),
            "best_candidate": {
                "bank_name": best_candidate['bank_name'],
                "question_score": best_candidate['question_score'],
                "option_score": best_candidate['option_score'],
                "reject_reason": best_candidate['reject_reason'],
                "guard_ok": best_candidate.get('guard_ok', True),
            } if best_candidate else None,
        })

        prompt = PromptBuilder.build_prompt(prompt_question, prompt_options, q_type, use_option_labels=use_option_labels)

        # 未达直返阈值时，检索相似题库参考题注入 AI Prompt（RAG 辅助）
        rag_references = question_bank_manager.find_rag_references(
            question=question,
            options=options,
            q_type=q_type,
            has_images=bool(image_items),
        )
        if rag_references:
            prompt = append_rag_references(prompt, rag_references)
            logger.info("已为 [%s] 注入 %s 条题库 RAG 参考题", request_id, len(rag_references))
            write_request_trace("question_bank_rag", request_id, {
                "count": len(rag_references),
                "references": [
                    {
                        "entry_id": ref['entry_id'],
                        "bank_name": ref['bank_name'],
                        "score": ref['score'],
                        "guard_warning": ref.get('guard_warning', ''),
                    }
                    for ref in rag_references
                ],
            })

        # 确定是否启用思考模式
        force_reasoning = False
        reasoning_reasons = []
        
        # 1. 检查题型的思考配置（优先级最高）
        type_reasoning_enabled = custom_model_manager.get_question_type_reasoning(q_type) or (
            bool(image_items) and custom_model_manager.get_question_type_reasoning('image')
        )
        if type_reasoning_enabled:
            force_reasoning = True
            reasoning_reasons.append("题型配置")

        # 1.5. 全局思考开关
        if ENABLE_REASONING:
            force_reasoning = True
            if "全局配置" not in reasoning_reasons:
                reasoning_reasons.append("全局配置")
        
        # 2. 兼容旧的自动启用逻辑
        if q_type == "multiple" and AUTO_REASONING_FOR_MULTIPLE:
            force_reasoning = True
            if "多选题" not in reasoning_reasons:
                reasoning_reasons.append("多选题")
        
        # 3. 带图片题目自动启用思考模式
        if image_urls and AUTO_REASONING_FOR_IMAGES:
            force_reasoning = True
            if "图片题" not in reasoning_reasons:
                reasoning_reasons.append("图片题")
        
        if reasoning_reasons:
            logger.info("启用思考模式：%s", '、'.join(reasoning_reasons))
        
        # 调用模型（计时）
        # 优先使用自定义模型，支持故障转移
        ai_start = time.time()
        
        type_models = custom_model_manager.get_available_model_ids_for_question(
            q_type,
            has_images=bool(image_urls)
        )
        
        reasoning = None
        raw_answer = None
        usage_info = None
        reasoning_used = False
        custom_model_id = None
        actual_provider = None
        model_name = None
        
        for model_id in type_models:
            model = custom_model_manager.get_model(model_id)
            if not model:
                continue

            logger.info("使用模型：%s", model_id)

            reasoning, raw_answer, usage_info, model_reasoning_used = _call_custom_model(
                model_id,
                prompt,
                image_urls,
                force_reasoning,
                image_items=image_items if image_items else None
            )

            if raw_answer:
                custom_model_id = model_id
                actual_provider = infer_provider_from_model(model_id, model)
                model_name = model.get('name', model_id)
                reasoning_used = model_reasoning_used
                break

            logger.warning("模型 %s 调用失败，尝试下一个模型", model_id)
        
        ai_time = time.time() - ai_start
        
        if not raw_answer:
            if not type_models:
                if image_urls:
                    error_message = "图片题未配置可用的多模态模型，请到模型管理页为图片题配置模型"
                else:
                    error_message = f"{q_type_name}未配置可用模型，请到模型管理页设置题型映射"
            else:
                error_message = "可用模型均调用失败，请检查模型配置或网络连接"
            logger.warning("答题失败：%s", error_message)
            return jsonify({"success": False, "error": error_message}), 500
        
        counts = usage_info or {}
        usage = model_usage(counts.get('prompt_tokens'), counts.get('completion_tokens'), counts.get('total_tokens'))
        g.answer_usage = usage
        
        # 处理答案
        processed_answer = AnswerProcessor.process_answer(
            raw_answer,
            q_type,
            options,
            use_option_labels=use_option_labels
        )
        ocs_answer = AnswerProcessor.resolve_answer_for_ocs(
            processed_answer,
            raw_answer,
            q_type,
            options,
            use_option_labels=use_option_labels
        )
        
        # 计算总耗时
        total_time = time.time() - start_time
        
        logger.info("完成搜题 [%s]，模型 %.2f 秒，总耗时 %.2f 秒", request_id, ai_time, total_time)
        
        # 记录到CSV文件
        save_to_csv(
            question=question,
            options=options,
            q_type=q_type_name,
            raw_answer=raw_answer,
            reasoning=reasoning,
            processed_answer=processed_answer,
            ai_time=ai_time,
            total_time=total_time,
            model_name=model_name,
            reasoning_used=reasoning_used,
            prompt_tokens=usage['prompt_tokens'],
            completion_tokens=usage['completion_tokens'],
            total_tokens=usage['total_tokens'],
            provider=actual_provider,
            detail=build_answer_detail(prompt_question, prompt_options, image_items) if image_items else None,
        )
        
        # 构建响应（OCS脚本格式：返回[题目, 答案, extra_data]）
        # extra_data格式：{ai: true, tags: [{text, title, color}]}
        # 注意：OCS脚本会在ai=true时自动添加"AI"标签（蓝色）
        # 所以我们只需要添加额外的标签来区分思考/非思考模式
        
        # 构建标签
        tags = []
        
        # 思考模式：添加"深度思考"标签（紫色），OCS会自动添加"AI"标签（蓝色）
        if reasoning_used:
            tags.append({
                "text": "深度思考",
                "title": "使用深度思考模式生成，答案更准确",
                "color": "purple"  # OCS支持的颜色：blue, green, red, yellow, gray, purple, orange
            })
            # 如果是多选题自动启用的思考模式
            if force_reasoning:
                tags.append({
                    "text": "自动思考",
                    "title": "多选题自动启用深度思考",
                    "color": "orange"
                })
        # 普通模式：不添加标签，OCS脚本会自动添加"AI"标签（蓝色）
        
        # 模型标签
        if rag_references:
            tags.append({
                "text": f"题库参考 {len(rag_references)}",
                "title": "已将相似题库参考题注入 AI 提示词辅助核对",
                "color": "yellow",
            })
        if custom_model_id:
            model = custom_model_manager.get_model(custom_model_id) or {}
            tags.append({
                "text": "内置预设" if model.get('is_builtin') else "自定义模型",
                "title": f"使用模型: {model_name}",
                "color": "green"
            })
        
        # OCS脚本期望的格式：[题目, 答案, extra_data]
        # ai=true 会让OCS自动添加"AI"标签
        ocs_format = [
            question,
            ocs_answer,
            {
                "ai": True,  # OCS会自动添加"AI"标签
                "tags": tags,  # 我们添加的额外标签（深度思考、模型等）
                "model": model_name,
                "provider": actual_provider,
                "reasoning_used": reasoning_used,
                "ai_time": round(ai_time, 2),
                "total_time": round(total_time, 2),
                # Token使用量（从API响应中提取）
                "usage": usage,
            }
        ]

        write_request_trace("response_ready", request_id, {
            "question_type": q_type,
            "question": question,
            "normalized_options": options,
            "image_items": image_items,
            "use_option_labels": use_option_labels,
            "raw_answer": raw_answer,
            "processed_answer": processed_answer,
            "ocs_format_answer": ocs_answer,
            "model_id": custom_model_id,
            "model_name": model_name,
            "provider": actual_provider,
            "reasoning_used": reasoning_used,
            "usage": usage,
        })
        
        # 返回兼容格式（同时支持OCS格式和原始格式）
        response_provider = actual_provider or ''
        
        return jsonify({
            "success": True,
            "source": "ai",
            "bank_hit": False,
            "rag_count": len(rag_references),
            "rag_references": [
                {
                    "bank_name": ref['bank_name'],
                    "score": ref['score'],
                    "question": ref['question'],
                    "answer_text": ref['answer_text'],
                    "guard_warning": ref.get('guard_warning', ''),
                }
                for ref in rag_references
            ],
            "question": question,
            "answer": processed_answer,
            "ocs_answer": ocs_answer,
            "type": q_type,
            "raw_answer": raw_answer,
            "model": model_name,
            "provider": response_provider,
            "reasoning_used": reasoning_used,
            "ai_time": round(ai_time, 2),
            "total_time": round(total_time, 2),
            # Token使用量（从API响应中提取）
            "usage": usage,
            # OCS脚本直接使用的格式
            "ocs_format": ocs_format
        })
    
    except Exception as e:
        error_time = time.time() - start_time
        write_request_trace("request_error", request_id, {
            "error": str(e),
            "elapsed_seconds": round(error_time, 3)
        })
        logger.exception("答题请求 [%s] 处理失败，耗时 %.2f 秒", request_id, error_time)
        return jsonify({"success": False, "error": "处理题目时发生服务器错误"}), 500


# ==================== API 路由 ====================

@app.route('/api/health', methods=['GET'])
def health_check():
    """健康检查"""
    runtime = custom_model_manager.get_runtime_summary()
    bank_summary = question_bank_manager.get_summary()
    return jsonify({
        "status": "ok" if runtime.get('can_answer_any') else "error",
        "service": "OCS AI Answerer (Multi-Model)",
        "version": SERVICE_VERSION,
        "reasoning_enabled": ENABLE_REASONING,
        "api_configured": runtime.get('can_answer_any'),
        "provider_count": runtime['provider_count'],
        "configured_provider_count": runtime['configured_provider_count'],
        "model_count": runtime.get('model_count', 0),
        "enabled_model_count": runtime.get('enabled_model_count', 0),
        "ready_question_types": runtime.get('ready_question_types', []),
        "has_multimodal_model": runtime.get('has_multimodal_model', False),
        "question_bank_enabled": bank_summary['enabled'],
        "question_bank_count": bank_summary['bank_count'],
        "question_bank_entry_count": bank_summary['entry_count'],
        "init_error": runtime.get('init_error')
    })


@app.route('/api/config', methods=['GET'])
@require_auth
def get_config():
    """获取当前运行设置。"""
    runtime = custom_model_manager.get_runtime_summary()
    config = {
        # 思考模式配置
        "ENABLE_REASONING": str(ENABLE_REASONING).lower(),
        "REASONING_EFFORT": REASONING_EFFORT,
        "AUTO_REASONING_FOR_MULTIPLE": str(AUTO_REASONING_FOR_MULTIPLE).lower(),
        "AUTO_REASONING_FOR_IMAGES": str(AUTO_REASONING_FOR_IMAGES).lower(),
        
        # 网络配置
        "HTTP_PROXY": HTTP_PROXY,
        "HTTPS_PROXY": HTTPS_PROXY,
        "TIMEOUT": str(TIMEOUT),
        "MAX_RETRIES": str(MAX_RETRIES),
        
        # 系统配置
        "HOST": os.getenv('HOST', HOST),
        "PORT": os.getenv('PORT', str(PORT)),
        "DEBUG": str(os.getenv('DEBUG', 'false')).lower(),
        "CSV_LOG_FILE": os.getenv('CSV_LOG_FILE', 'ocs_answers_log.csv'),
        "LOG_LEVEL": os.getenv('LOG_LEVEL', 'INFO'),
    }
    
    config["_runtime"] = {
        "model_count": runtime.get('model_count', 0),
        "enabled_model_count": runtime.get('enabled_model_count', 0),
        "ready_question_types": runtime.get('ready_question_types', []),
        "mapped_question_types": runtime.get('mapped_question_types', {}),
        "has_multimodal_model": runtime.get('has_multimodal_model', False),
        "can_answer_any": runtime.get('can_answer_any', False),
        "init_error": runtime.get('init_error')
    }
    
    return jsonify(config)


@app.route('/api/config', methods=['POST'])
@require_auth
def save_config():
    """保存配置到 .env 文件（需要认证）- 匹配修改而非覆盖"""
    try:
        config_data = request.get_json(silent=True)
        if not isinstance(config_data, dict) or not config_data:
            return jsonify({"error": "无效的配置数据"}), 400

        config_data = {
            key: value for key, value in config_data.items()
            if key in CONFIG_EDITABLE_KEYS
        }

        is_valid, validation_error = validate_config_updates(config_data)
        if not is_valid:
            return jsonify({"error": validation_error}), 400

        # .env 文件路径
        env_file = ENV_FILE
        
        # 读取现有的 .env 文件内容（逐行）
        lines = []
        if os.path.exists(env_file):
            with open(env_file, 'r', encoding='utf-8') as f:
                lines = f.readlines()
        
        # 创建配置键到新值的映射
        updated_keys = set()
        
        # 逐行处理，匹配并修改
        new_lines = []
        for line in lines:
            stripped = line.strip()
            
            # 保留注释和空行
            if not stripped or stripped.startswith('#'):
                new_lines.append(line)
                continue
            
            # 解析配置行
            if '=' in stripped:
                key = stripped.split('=', 1)[0].strip()
                
                # 如果这个key在更新数据中，替换它
                if key in config_data:
                    value = config_data[key]
                    # 处理空值
                    if value == '' or value is None:
                        new_lines.append(f"{key}=\n")
                    else:
                        new_lines.append(f"{key}={value}\n")
                    updated_keys.add(key)
                else:
                    # 保留原有配置
                    new_lines.append(line)
            else:
                # 保留格式不正确的行
                new_lines.append(line)
        
        # 添加新的配置项（如果有）
        new_keys = set(config_data.keys()) - updated_keys
        if new_keys:
            new_lines.append("\n# 新增配置项\n")
            for key in sorted(new_keys):
                value = config_data[key]
                if value == '' or value is None:
                    new_lines.append(f"{key}=\n")
                else:
                    new_lines.append(f"{key}={value}\n")
        
        # 写入文件
        write_file_atomically(env_file, ''.join(new_lines))

        # 检测哪些配置项需要重启才能生效（绑定监听端口 / Flask 启动参数）
        restart_keys = []
        current_runtime = {
            'HOST': str(HOST),
            'PORT': str(PORT),
            'DEBUG': str(DEBUG).lower(),
        }
        for key in CONFIG_RESTART_REQUIRED_KEYS:
            if key in config_data:
                new_value = str(config_data[key]).strip()
                if key == 'DEBUG':
                    new_value = new_value.lower()
                if new_value != current_runtime.get(key, ''):
                    restart_keys.append(key)

        # 将新配置同步到当前进程环境变量，并热重载运行时全局配置
        # 这样除 HOST/PORT/DEBUG 外的设置都无需重启脚本即可立即生效
        for key, value in config_data.items():
            os.environ[key] = '' if value is None else str(value)
        reload_runtime_config()

        restart_required = len(restart_keys) > 0
        if restart_required:
            note = f"以下配置需重启服务才能生效: {', '.join(restart_keys)}；其余配置已即时生效"
        else:
            note = "配置已即时生效，无需重启服务"

        logger.info(f"配置已保存到 {env_file}，更新了 {len(updated_keys)} 个配置项，新增了 {len(new_keys)} 个配置项；{note}")
        return jsonify({
            "success": True,
            "message": "配置已成功保存到 .env 文件",
            "file": str(env_file),
            "updated": len(updated_keys),
            "added": len(new_keys),
            "restart_required": restart_required,
            "restart_keys": restart_keys,
            "note": note
        })
        
    except Exception as e:
        logger.error(f"保存配置失败: {str(e)}")
        return jsonify({"error": f"保存配置失败: {str(e)}"}), 500


@app.route('/api/restart', methods=['POST'])
@require_auth
def restart_server():
    """重启服务器（需要认证）"""
    try:
        import sys
        import os
        import threading
        import subprocess
        
        def do_restart():
            """延迟重启以便响应返回"""
            import time
            time.sleep(1)  # 等待响应返回
            logger.info("正在重启服务器...")
            
            # 检测是否为 PyInstaller 打包环境
            if getattr(sys, 'frozen', False):
                # 打包后的 exe 环境
                executable = sys.executable  # exe 文件路径
                logger.info(f"检测到打包环境，重启 exe: {executable}")
                restart_env = {**os.environ, 'PYINSTALLER_RESET_ENVIRONMENT': '1'}
                
                # 直接启动新的 exe 进程
                if os.name == 'nt':  # Windows
                    subprocess.Popen([executable], env=restart_env,
                                   creationflags=subprocess.CREATE_NEW_CONSOLE)
                else:  # Linux/Mac
                    subprocess.Popen([executable], env=restart_env)
                
                # 退出当前进程
                os._exit(0)
            else:
                # 普通 Python 脚本环境
                python = sys.executable
                script = os.path.abspath(__file__)
                logger.info(f"检测到脚本环境，重启: {python} {script}")
                
                if os.name == 'nt':  # Windows
                    subprocess.Popen([python, script], 
                                   creationflags=subprocess.CREATE_NEW_CONSOLE)
                    os._exit(0)
                else:  # Linux/Mac
                    os.execv(python, [python, script])
        
        # 在后台线程中执行重启
        threading.Thread(target=do_restart, daemon=True).start()
        
        return jsonify({
            "success": True,
            "message": "服务器将在 1 秒后重启"
        })
        
    except Exception as e:
        logger.error(f"重启服务器失败: {str(e)}")
        return jsonify({"error": f"重启失败: {str(e)}"}), 500


def filtered_answer_rows():
    file_path = Path(os.getenv('CSV_LOG_FILE', 'ocs_answers_log.csv'))
    search = request.args.get('search', '').strip().casefold()
    question_type = request.args.get('type', '')
    reasoning = request.args.get('reasoning', '')
    reasoning = {'思考模式': '是', '普通模式': '否'}.get(reasoning, reasoning)
    date_filter = request.args.get('date', 'all')
    today = datetime.now().date()
    earliest = latest = None
    if date_filter in ('today', 'week', 'month'):
        days = {'today': 0, 'week': 6, 'month': 29}[date_filter]
        earliest, latest = today - timedelta(days=days), today
    elif date_filter == 'custom' and request.args.get('custom_date'):
        start, _, end = request.args['custom_date'].partition(',')
        earliest = datetime.strptime(start, '%Y-%m-%d').date()
        latest = datetime.strptime(end, '%Y-%m-%d').date() if end else earliest

    with answer_log_lock:
        try:
            stream = file_path.open(newline='', encoding='utf-8-sig')
        except FileNotFoundError:
            return
        with stream:
            for row in csv.DictReader(stream):
                if search and not any(search in str(value or '').casefold() for value in row.values()):
                    continue
                if question_type and row.get('题型') != question_type:
                    continue
                if reasoning and (row.get('思考模式') or '否') != reasoning:
                    continue
                if earliest and latest:
                    record_date = (row.get('时间戳') or '')[:10]
                    if not earliest.isoformat() <= record_date <= latest.isoformat():
                        continue
                row.pop(None, None)
                yield row


@app.route('/api/csv/stats', methods=['GET'])
@require_auth
def get_csv_stats():
    """获取CSV统计数据（支持筛选）"""
    try:
        stats = {
            'total': 0,
            'avgTime': 0,
            'reasoningCount': 0,
            'totalTime': 0,
            'totalCost': 0,
            'totalTokens': None,
            'inputTokens': None,
            'outputTokens': None,
            'typeCounts': {},
            'timeRanges': {'0-2秒': 0, '2-5秒': 0, '5-10秒': 0, '10秒以上': 0},
            'reasoningCounts': {'思考模式': 0, '普通模式': 0},
            'dailyCounts': {}
        }

        total_ai_time = 0
        for row in filtered_answer_rows():

            stats['total'] += 1

            # AI耗时
            ai_time = float(row.get('AI耗时(秒)', 0) or 0)
            total_ai_time += ai_time

            # 总耗时
            stats['totalTime'] += float(row.get('总耗时(秒)', 0) or 0)

            # 费用
            stats['totalCost'] += float(row.get('费用(元)', 0) or 0)

            # Token统计
            for key, column in (('totalTokens', '总Token'), ('inputTokens', '输入Token'), ('outputTokens', '输出Token')):
                count = parse_token_count(row.get(column))
                if count is not None:
                    stats[key] = (stats[key] or 0) + count

            # 思考模式
            if row.get('思考模式', '') == '是':
                stats['reasoningCount'] += 1
                stats['reasoningCounts']['思考模式'] += 1
            else:
                stats['reasoningCounts']['普通模式'] += 1

            # 题型分布
            q_type = row.get('题型', '未知')
            stats['typeCounts'][q_type] = stats['typeCounts'].get(q_type, 0) + 1

            # 耗时分布
            if ai_time <= 2:
                stats['timeRanges']['0-2秒'] += 1
            elif ai_time <= 5:
                stats['timeRanges']['2-5秒'] += 1
            elif ai_time <= 10:
                stats['timeRanges']['5-10秒'] += 1
            else:
                stats['timeRanges']['10秒以上'] += 1

            # 每日答题量
            timestamp = row.get('时间戳', '')
            if timestamp:
                date = timestamp.split(' ')[0]
                stats['dailyCounts'][date] = stats['dailyCounts'].get(date, 0) + 1

        # 计算平均值
        if stats['total'] > 0:
            stats['avgTime'] = total_ai_time / stats['total']
            stats['totalTime'] = stats['totalTime'] / 60  # 转换为分钟

        return jsonify(stats)

    except Exception as e:
        logger.error(f"获取统计数据失败: {str(e)}")
        return jsonify({"error": f"获取统计数据失败: {str(e)}"}), 500


@app.route('/api/csv', methods=['GET'])
@require_auth
def get_csv():
    """获取CSV日志文件（返回JSON格式，支持分页和筛选，时间倒序）"""
    page = request.args.get('page', type=int)
    page_size = request.args.get('page_size', type=int)
    export_all = request.args.get('export', '') == 'true'
    if (page is not None and page < 1) or (page_size is not None and not 1 <= page_size <= 500):
        return jsonify(error='分页参数无效'), 400

    try:
        all_data = list(filtered_answer_rows())
        # 按时间戳倒序排序（最新的在前面）
        all_data.sort(key=lambda x: x.get('时间戳', ''), reverse=True)

        total = len(all_data)

        # 如果是导出全部数据
        if export_all:
            for row in all_data:
                row.pop('图文记录ID', None)
            return jsonify({
                "data": all_data,
                "total": total
            })

        # 如果没有分页参数，返回全部数据
        if page is None or page_size is None:
            return jsonify({
                "data": all_data,
                "total": total
            })

        # 分页处理
        total_pages = (total + page_size - 1) // page_size if total > 0 else 0
        start = (page - 1) * page_size
        end = min(start + page_size, total)

        if start >= total or start < 0:
            paginated_data = []
        else:
            paginated_data = all_data[start:end]

        return jsonify({
            "data": paginated_data,
            "total": total,
            "page": page,
            "page_size": page_size,
            "total_pages": total_pages
        })

    except Exception as e:
        logger.error(f"读取CSV文件失败: {str(e)}")
        return jsonify({"error": f"读取CSV文件失败: {str(e)}"}), 500


@app.get('/api/csv/detail/<detail_id>')
@require_auth
def get_csv_detail(detail_id):
    if not re.fullmatch(r'[0-9a-f]{32}', detail_id):
        return jsonify(error='图文记录不存在'), 404

    database = answer_detail_database(os.getenv('CSV_LOG_FILE', 'ocs_answers_log.csv'))
    try:
        with answer_log_lock:
            if database.is_file():
                with closing(sqlite3.connect(database)) as connection:
                    row = connection.execute('SELECT content FROM details WHERE id = ?', (detail_id,)).fetchone()
                    if row:
                        return jsonify(json.loads(row[0]))
    except (sqlite3.Error, ValueError):
        logger.exception('读取答题记录图片失败')
        return jsonify(error='无法读取图文记录'), 500
    return jsonify(error='图文记录不存在'), 404


@app.route('/api/csv/clear', methods=['POST'])
@require_auth
def clear_csv():
    """清空CSV日志文件（保留表头，需要认证）"""
    csv_file = os.getenv('CSV_LOG_FILE', 'ocs_answers_log.csv')
    
    try:
        buffer = io.StringIO(newline='')
        csv.writer(buffer, lineterminator='\n').writerow(CSV_HEADERS)
        with answer_log_lock:
            write_file_atomically(csv_file, '\ufeff' + buffer.getvalue(), newline='')
            answer_detail_database(csv_file).unlink(missing_ok=True)
        
        logger.info(f"CSV文件已清空: {csv_file}")
        return jsonify({
            "success": True,
            "message": "CSV文件已清空（保留表头）",
            "file": csv_file
        })
    except Exception as e:
        logger.error(f"清空CSV文件失败: {str(e)}")
        return jsonify({"success": False, "error": f"清空CSV文件失败: {str(e)}"}), 500


# ==================== 自定义模型管理API ====================

MODEL_FIELDS = {
    'name', 'model_name', 'is_multimodal', 'max_tokens', 'supports_reasoning',
    'reasoning_param_name', 'reasoning_param_value', 'enabled',
}


def validate_provider_config(payload, current=None):
    current = current or {}
    name = payload.get('name', current.get('name', ''))
    if not isinstance(name, str) or not name.strip():
        raise ValueError('请填写供应商名称')
    protocol = payload.get('api_protocol', current.get('api_protocol', MODEL_API_CHAT))
    if protocol not in MODEL_API_PROTOCOLS:
        raise ValueError('不支持的接口协议')
    default_provider, default_url = NATIVE_MODEL_DEFAULTS.get(protocol, ('openai', ''))
    base_url = payload.get('base_url', current.get('base_url', default_url))
    base_url = base_url.strip().rstrip('/') if isinstance(base_url, str) else ''
    base_url = base_url or default_url
    parsed = http_url(base_url)
    if not parsed or parsed.query:
        raise ValueError('请输入有效的供应商 API 地址')
    auth_required = payload.get('auth_required', current.get('auth_required', True))
    enabled = payload.get('enabled', current.get('enabled', True))
    if type(auth_required) is not bool or type(enabled) is not bool:
        raise ValueError('供应商状态与鉴权选项必须是布尔值')
    api_key = payload.get('api_key', current.get('api_key', '')) if auth_required else ''
    if not isinstance(api_key, str) or (api_key and not re.fullmatch(r'[!-~]+', api_key)):
        raise ValueError('供应商 API 密钥只能包含可见 ASCII 字符')
    if api_key and 'api_key' not in payload and base_url != current.get('base_url', '').rstrip('/'):
        raise ValueError('API 地址已更改，请填写新地址的 API 密钥或清除原密钥')
    provider_type = current.get('provider', default_provider)
    if protocol != current.get('api_protocol'):
        provider_type = default_provider
    return {
        'name': name.strip(), 'api_protocol': protocol, 'base_url': base_url, 'api_key': api_key,
        'provider': provider_type, 'enabled': enabled, 'auth_required': auth_required,
    }


def validate_model_fields(payload, provider, current=None):
    config = {key: value for key, value in payload.items() if key in MODEL_FIELDS}
    current = current or {}
    model = {**current, **config}
    protocol = provider['api_protocol']
    if protocol in NATIVE_MODEL_DEFAULTS and 'reasoning_param_value' not in model:
        config['reasoning_param_value'] = ''
    for field in ('name', 'model_name'):
        value = model.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f'{field} 不能为空')
        if field in config:
            config[field] = value.strip()
    if protocol == MODEL_API_GEMINI:
        try:
            gemini_endpoint(provider['base_url'], model['model_name'].strip())
        except NativeModelError as error:
            raise ValueError(str(error)) from error
    limit = model.get('max_tokens')
    if limit is not None and (type(limit) is not int or limit < 1):
        raise ValueError('输出上限需要是正整数，留空可使用上游默认值')
    for field in ('is_multimodal', 'supports_reasoning', 'enabled'):
        if field in config and type(config[field]) is not bool:
            raise ValueError(f'{field} 必须是布尔值')
    param = model.get('reasoning_param_name', 'reasoning_effort')
    if not isinstance(param, str) or not re.fullmatch(r'[a-zA-Z_][a-zA-Z_0-9]*', param):
        raise ValueError('思考参数名只能包含英文字母、数字或下划线')
    if 'reasoning_param_value' in config and not isinstance(config['reasoning_param_value'], (str, bool, int, float, dict)):
        raise ValueError('思考参数值格式无效')
    return config


def resolve_model_provider(manager, payload, current=None):
    """兼容旧模型写入接口。连接参数单独变化时只重新关联该模型。"""
    current = current or {}
    if 'provider_id' in payload:
        provider_id = payload['provider_id']
        if not isinstance(provider_id, str) or provider_id not in manager.providers:
            raise ValueError('请选择有效的供应商')
        if any(field in payload for field in PROVIDER_CONNECTION_FIELDS):
            raise ValueError('请在供应商页面修改连接设置')
        return provider_id, manager.providers[provider_id]

    connection = {field: payload[field] for field in PROVIDER_CONNECTION_FIELDS
                  if field in payload and not (field == 'api_key' and payload[field] is None)}
    if current and not connection:
        provider_id = current['provider_id']
        if provider_id not in manager.providers:
            raise ValueError('请选择有效的供应商')
        return provider_id, manager.providers[provider_id]

    provider = validate_provider_config(
        {'name': '自定义供应商', 'api_protocol': MODEL_API_COMPAT_OPENAI, **connection} if not current
        else {'name': '自定义供应商', **connection},
        current,
    )
    if 'provider' in connection:
        provider_type = connection['provider']
        if not isinstance(provider_type, str) or not provider_type.strip():
            raise ValueError('provider 不能为空')
        provider['provider'] = provider_type.strip()
    provider_id = current.get('provider_id')
    original = manager.providers.get(provider_id)
    if original and all(original.get(field) == provider[field] for field in PROVIDER_CONNECTION_FIELDS):
        return provider_id, original
    return None, provider


def public_model_config(config):
    result = {key: value for key, value in config.items() if key != 'api_key'}
    result['api_key_configured'] = bool(config.get('api_key'))
    result['available'] = model_is_available(config)
    return result


def read_provider_models(base_url, protocol, api_key):
    is_gemini = protocol == MODEL_API_GEMINI
    if is_gemini:
        url = gemini_api_root(base_url) + '/models'
        headers = {'x-goog-api-key': api_key} if api_key else {}
        params = {'pageSize': 1000}
        cursor_field = 'pageToken'
    elif protocol == MODEL_API_ANTHROPIC:
        url = anthropic_api_root(base_url) + '/models'
        headers = anthropic_headers(url, api_key)
        params = {'limit': 100}
        cursor_field = 'after_id'
    else:
        base = urlsplit(base_url)
        path = re.sub(r'/(?:chat/completions|responses|models)$', '', base.path.rstrip('/'))
        if base.hostname == 'api.openai.com' and not path:
            path = '/v1'
        url = urlunsplit(base._replace(path=path + '/models'))
        headers = {'Authorization': f'Bearer {api_key}'} if api_key else {}
        params = {}
        cursor_field = None

    catalog = {}
    seen_cursors = set()
    deadline = time.monotonic() + min(TIMEOUT, 25)
    with create_http_client(timeout=min(TIMEOUT, 25), follow_redirects=False) as client:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise NativeModelError(504, '拉取供应商模型列表超时')
            response = decode_model_response(
                client.get(url, headers=headers, params=params, timeout=remaining), api_key,
            )
            rows = response.get('models' if is_gemini else 'data')
            if not isinstance(rows, list):
                raise NativeModelError(502, '供应商没有返回可识别的模型列表')
            for row in rows:
                if not isinstance(row, dict):
                    continue
                if is_gemini:
                    methods = row.get('supportedGenerationMethods')
                    if isinstance(methods, list) and 'generateContent' not in methods:
                        continue
                    name = row.get('name')
                    model_id = catalog_model_name(name, protocol) if isinstance(name, str) else None
                    display_name = row.get('displayName')
                else:
                    model_id = row.get('id')
                    display_name = row.get('display_name')
                if isinstance(model_id, str) and model_id.strip():
                    label = display_name.strip() if isinstance(display_name, str) else ''
                    catalog[model_id] = {'id': model_id, 'name': label or model_id}

            if is_gemini:
                cursor = response.get('nextPageToken')
            elif cursor_field == 'after_id' and response.get('has_more'):
                cursor = response.get('last_id')
                if not cursor:
                    raise NativeModelError(502, '供应商模型列表缺少下一页游标')
            else:
                cursor = None
            if not cursor:
                break
            if not isinstance(cursor, str) or cursor in seen_cursors:
                raise NativeModelError(502, '供应商模型列表返回了无效的分页游标')
            seen_cursors.add(cursor)
            params[cursor_field] = cursor

    return sorted(catalog.values(), key=lambda entry: entry['id'].casefold())


@app.route('/api/models/catalog', methods=['POST'])
@require_auth
def list_provider_models():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='需要 JSON 请求对象'), 400

    model_id = data.get('model_id')
    saved = {}
    if model_id is not None:
        if not isinstance(model_id, str):
            return jsonify(error='已保存的模型标识无效'), 400
        saved = custom_model_manager.get_model(model_id)
        if saved is None:
            return jsonify(error='已保存的模型不存在'), 404

    protocol = data.get('api_protocol', saved.get('api_protocol', MODEL_API_COMPAT_OPENAI))
    if protocol not in MODEL_API_PROTOCOLS:
        return jsonify(error='不支持的模型接口协议'), 400
    base_url = data.get('base_url', saved.get('base_url', ''))
    if isinstance(base_url, str):
        base_url = base_url.strip()
    if not base_url and protocol in (MODEL_API_ANTHROPIC, MODEL_API_GEMINI):
        base_url = NATIVE_MODEL_DEFAULTS[protocol][1]
    parsed = http_url(base_url)
    if not parsed or parsed.query:
        return jsonify(error='请输入有效的服务商 API 地址'), 400

    if 'api_key' in data:
        api_key = data['api_key']
    elif saved.get('api_key'):
        if base_url.rstrip('/') != saved['base_url'].rstrip('/'):
            return jsonify(error='API 地址已更改，请为新地址填写 API 密钥'), 400
        api_key = saved['api_key']
    else:
        api_key = None
    if not isinstance(api_key, str) or not re.fullmatch(r'[!-~]+', api_key):
        return jsonify(error='请填写服务商 API 密钥'), 400

    return provider_catalog_response(base_url, protocol, api_key)


def provider_catalog_response(base_url, protocol, api_key):
    try:
        return jsonify(models=read_provider_models(base_url, protocol, api_key))
    except NativeModelError as error:
        return jsonify(error=str(error)), 502
    except Exception as error:
        message = str(error).replace(api_key, '[已隐藏]') if api_key else str(error)
        logger.warning('拉取供应商模型列表失败：%s', message[:500])
        return jsonify(error='无法连接供应商的模型列表接口，请检查 API 地址和网络'), 502


def public_provider_config(provider, model_count):
    return {
        'name': provider['name'], 'base_url': provider['base_url'], 'api_protocol': provider['api_protocol'],
        'enabled': provider.get('enabled', True), 'auth_required': provider.get('auth_required', True),
        'api_key_configured': bool(provider.get('api_key')), 'model_count': model_count,
    }


@app.route('/api/providers', methods=['GET', 'POST'])
@require_auth
def manage_providers():
    manager = custom_model_manager
    with manager.lock:
        if request.method == 'GET':
            counts = {}
            for model in manager.models.values():
                provider_id = model['provider_id']
                counts[provider_id] = counts.get(provider_id, 0) + 1
            return jsonify(providers={
                provider_id: public_provider_config(provider, counts.get(provider_id, 0))
                for provider_id, provider in manager.providers.items()
            })

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error='需要 JSON 请求对象'), 400
        try:
            provider = validate_provider_config(data)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        provider_id = 'provider_' + secrets.token_hex(8)
        if not manager.save_provider(provider_id, provider):
            return jsonify(error='保存配置失败'), 500
        return jsonify(provider_id=provider_id, provider=public_provider_config(provider, 0)), 201


@app.route('/api/providers/<provider_id>', methods=['PUT', 'DELETE'])
@require_auth
def manage_provider(provider_id):
    manager = custom_model_manager
    with manager.lock:
        current = manager.providers.get(provider_id)
        if current is None:
            return jsonify(error='供应商不存在'), 404
        models = [model for model in manager.models.values() if model['provider_id'] == provider_id]
        if request.method == 'DELETE':
            if models:
                return jsonify(error='请先移除或转移该供应商下的模型'), 409
            if not manager.delete_provider(provider_id):
                return jsonify(error='保存配置失败'), 500
            return jsonify(success=True)

        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error='需要 JSON 请求对象'), 400
        try:
            provider = validate_provider_config(data, current)
            if provider['api_protocol'] != current['api_protocol']:
                for model in models:
                    validate_model_fields({}, provider, model)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        if not manager.save_provider(provider_id, provider):
            return jsonify(error='保存配置失败'), 500
        return jsonify(provider=public_provider_config(provider, len(models)))


@app.route('/api/providers/<provider_id>/catalog', methods=['GET'])
@require_auth
def saved_provider_catalog(provider_id):
    manager = custom_model_manager
    with manager.lock:
        provider = manager.providers.get(provider_id)
    if provider is None:
        return jsonify(error='供应商不存在'), 404
    if not provider_has_credentials(provider):
        return jsonify(error='请先保存供应商 API 密钥'), 400
    if not provider['base_url']:
        return jsonify(error='请先设置供应商 API 地址'), 400
    if not provider.get('enabled', True):
        return jsonify(error='请先启用该供应商'), 400
    return provider_catalog_response(provider['base_url'], provider['api_protocol'], provider.get('api_key', ''))


@app.route('/api/providers/<provider_id>/models', methods=['POST'])
@require_auth
def import_provider_models(provider_id):
    data = request.get_json(silent=True)
    entries = data.get('models') if isinstance(data, dict) else None
    if not isinstance(entries, list) or not entries or any(not isinstance(entry, dict) for entry in entries):
        return jsonify(error='请提交至少一个模型'), 400

    manager = custom_model_manager
    with manager.lock:
        provider = manager.providers.get(provider_id)
        if provider is None:
            return jsonify(error='供应商不存在'), 404
        protocol = provider['api_protocol']
        known = {catalog_model_name(model['model_name'], protocol) for model in manager.models.values()
                 if model['provider_id'] == provider_id}
        added, skipped = {}, []
        try:
            for entry in entries:
                config = validate_model_fields(entry, provider)
                model_name = catalog_model_name(config['model_name'], protocol)
                if model_name in known:
                    skipped.append(model_name)
                    continue
                known.add(model_name)
                config.update(provider_id=provider_id, model_name=model_name)
                added['model_' + secrets.token_hex(8)] = config
        except ValueError as error:
            return jsonify(error=str(error)), 400
        if not manager.add_models(added):
            return jsonify(error='保存配置失败'), 500
        return jsonify(model_ids=list(added), skipped=skipped), 201 if added else 200


@app.route('/api/models', methods=['GET'])
@require_auth
def get_custom_models():
    """
    获取所有自定义模型列表（需要认证）
    
    查询参数:
        enabled_only: 是否只返回启用的模型（true/false）
    
    响应:
        {
            "success": true,
            "models": {
                "model_id": {...},
                ...
            },
            "question_type_models": {...}
        }
    """
    try:
        enabled_only = request.args.get('enabled_only', 'false').lower() == 'true'
        with custom_model_manager.lock:
            models = custom_model_manager.get_all_models(enabled_only=enabled_only)
            safe_models = {model_id: public_model_config(config) for model_id, config in models.items()}
            mappings = copy.deepcopy(custom_model_manager.question_type_models)
        return jsonify({
            "success": True,
            "models": safe_models,
            "question_type_models": mappings
        })
    except Exception as e:
        logger.error(f"获取自定义模型列表失败: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/models/<model_id>', methods=['GET'])
@require_auth
def get_custom_model(model_id):
    """获取单个自定义模型详情（需要认证）"""
    try:
        model = custom_model_manager.get_model(model_id)
        if not model:
            return jsonify({"success": False, "error": "模型不存在"}), 404

        return jsonify({
            "success": True,
            "model": public_model_config(model)
        })
    except Exception as e:
        logger.error(f"获取模型详情失败: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/models', methods=['POST'])
@require_auth
def add_custom_model():
    """
    添加自定义模型（需要认证）
    
    请求体:
        {
            "model_id": "my_model",
            "name": "我的模型",
            "provider": "openai",
            "api_key": "sk-xxx",
            "base_url": "https://api.example.com/v1",
            "model_name": "gpt-4",
            "is_multimodal": false,
            "max_tokens": 2000,
            "supports_reasoning": false
        }
    """
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"success": False, "error": "无效的请求数据"}), 400
        
        model_id = data.get('model_id')
        if not isinstance(model_id, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]{0,79}', model_id):
            return jsonify({"success": False, "error": "模型 ID 需要由字母、数字、下划线、横线或点组成"}), 400

        manager = custom_model_manager
        with manager.lock:
            if model_id in manager.models:
                return jsonify(success=False, error='模型 ID 已存在'), 400
            provider_id, provider = resolve_model_provider(manager, data)
            model_config = validate_model_fields(data, provider)
            previous_providers = manager.providers.copy()
            if provider_id is None:
                model_config = manager._separate_legacy_connection({
                    **model_config, **{field: provider[field] for field in PROVIDER_CONNECTION_FIELDS},
                })
            else:
                model_config['provider_id'] = provider_id
            if not manager.add_models({model_id: model_config}):
                manager.providers = previous_providers
                return jsonify(success=False, error='保存配置失败'), 500
        return jsonify(success=True, message='模型添加成功')
    except ValueError as error:
        return jsonify(success=False, error=str(error)), 400
    except Exception as e:
        logger.error(f"添加自定义模型失败: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/models/<model_id>', methods=['PUT'])
@require_auth
def update_custom_model(model_id):
    """
    更新自定义模型（需要认证）
    
    请求体: 同添加模型，但所有字段都是可选的
    """
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not data:
            return jsonify({"success": False, "error": "无效的请求数据"}), 400

        manager = custom_model_manager
        with manager.lock:
            current = manager.get_model(model_id)
            if current is None:
                return jsonify(success=False, error='模型不存在'), 404
            provider_id, provider = resolve_model_provider(manager, data, current)
            model_config = validate_model_fields(data, provider, current)
            if 'provider_id' in data:
                protocol = provider['api_protocol']
                previous_name = catalog_model_name(current['model_name'], protocol)
                new_name = catalog_model_name(model_config.get('model_name', current['model_name']), protocol)
                if (provider_id != current['provider_id'] or new_name != previous_name) and any(
                    other_id != model_id and other['provider_id'] == provider_id
                    and catalog_model_name(other['model_name'], protocol) == new_name
                    for other_id, other in manager.models.items()
                ):
                    return jsonify(success=False, error='该供应商下已添加此模型'), 409
            previous_providers = manager.providers.copy()
            if provider_id is None:
                model_config = manager._separate_legacy_connection({
                    **model_config, **{field: provider[field] for field in PROVIDER_CONNECTION_FIELDS},
                })
            else:
                model_config['provider_id'] = provider_id
            success, message = manager.update_model(model_id, model_config)
            if not success:
                manager.providers = previous_providers
        
        if success:
            return jsonify({"success": True, "message": message})
        else:
            return jsonify({"success": False, "error": message}), 400
    except ValueError as error:
        return jsonify(success=False, error=str(error)), 400
    except Exception as e:
        logger.error(f"更新自定义模型失败: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/models/<model_id>', methods=['DELETE'])
@require_auth
def delete_custom_model(model_id):
    """删除自定义模型（需要认证）"""
    try:
        with custom_model_manager.lock:
            success, message = custom_model_manager.delete_model(model_id)
        
        if success:
            return jsonify({"success": True, "message": message})
        else:
            return jsonify({"success": False, "error": message}), 400
    except Exception as e:
        logger.error(f"删除自定义模型失败: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/models/question-types/<question_type>', methods=['GET'])
@require_auth
def get_question_type_models(question_type):
    """
    获取指定题型使用的模型列表（需要认证）
    
    路径参数:
        question_type: single/multiple/judgement/completion/image
    """
    try:
        model_ids = custom_model_manager.get_question_type_models(question_type)
        return jsonify({
            "success": True,
            "question_type": question_type,
            "model_ids": model_ids,
            "enable_reasoning": custom_model_manager.get_question_type_reasoning(question_type),
        })
    except Exception as e:
        logger.error(f"获取题型模型列表失败: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/models/question-types/<question_type>', methods=['PUT'])
@require_auth
def set_question_type_models(question_type):
    """
    设置指定题型使用的模型列表和思考配置（需要认证）
    
    请求体:
        {
            "model_ids": ["model1", "model2", ...],
            "enable_reasoning": true/false  // 可选，是否启用思考模式
        }
    
    说明:
        - 列表按优先级排序，系统会优先使用靠前的模型
        - 对于图片题，会自动选择支持多模态的模型
        - enable_reasoning: 为该题型启用思考模式（原生思考模型会自动启用，无需配置）
    """
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"success": False, "error": "无效的请求数据"}), 400
        
        model_ids = data.get('model_ids', [])
        if not isinstance(model_ids, list) or not all(isinstance(model_id, str) for model_id in model_ids):
            return jsonify({"success": False, "error": "model_ids 必须是字符串数组"}), 400
        
        # 获取思考模式配置（可选）
        enable_reasoning = data.get('enable_reasoning', None)
        if enable_reasoning is not None and type(enable_reasoning) is not bool:
            return jsonify(success=False, error='enable_reasoning 必须是布尔值'), 400

        with custom_model_manager.lock:
            success, message = custom_model_manager.set_question_type_models(
                question_type, model_ids, enable_reasoning,
            )
        
        if success:
            return jsonify({"success": True, "message": message})
        else:
            return jsonify({"success": False, "error": message}), 400
    except Exception as e:
        logger.error(f"设置题型模型列表失败: {str(e)}")
        return jsonify({"success": False, "error": str(e)}), 500


@app.route('/api/models/question-types', methods=['PUT'])
@require_auth
def set_question_type_mappings():
    """一次性保存多个题型的模型路由。"""
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get('mappings'), dict):
            return jsonify(success=False, error='mappings 必须是对象'), 400

        with custom_model_manager.lock:
            success, message = custom_model_manager.set_question_type_mappings(data['mappings'])

        if success:
            return jsonify(success=True, message=message)
        return jsonify(success=False, error=message), 400
    except Exception as e:
        logger.error(f"批量设置题型模型列表失败: {str(e)}")
        return jsonify(success=False, error=str(e)), 500


@app.route('/api/models/test/<model_id>', methods=['POST'])
@require_auth
def test_custom_model(model_id):
    model = custom_model_manager.get_model(model_id)
    if not model:
        return jsonify(success=False, error='模型不存在'), 404
    if not model['provider_enabled']:
        return jsonify(success=False, error='请先启用此模型的供应商'), 400
    if not model['base_url'] or not provider_has_credentials(model):
        return jsonify(success=False, error='请先完善供应商连接配置'), 400

    data = request.get_json(silent=True)
    if data is None:
        data = {}
    if not isinstance(data, dict):
        return jsonify(success=False, error='无效的测试数据'), 400

    prompt = data.get('test_prompt', '请用一句话介绍你自己')
    if not isinstance(prompt, str) or not prompt.strip():
        return jsonify(success=False, error='测试内容不能为空'), 400

    image_items = []
    if data.get('image'):
        if not model.get('is_multimodal'):
            return jsonify(success=False, error='请先为此模型启用图片输入'), 400
        try:
            image_items.append({"url": normalize_image_source(data['image']), "label": "测试图片"})
        except ValueError as error:
            return jsonify(success=False, error=str(error)), 400

    start = time.monotonic()
    try:
        _, answer, usage, _ = request_model(
            model, prompt, image_items, data.get('enable_reasoning') is True, timeout=min(TIMEOUT, 60)
        )
        if not answer:
            return jsonify(success=False, error='模型未返回可显示的回答，请检查输出上限或思考模式'), 502
        return jsonify(
            success=True, response=answer, latency=round(time.monotonic() - start, 2),
            tokens={"prompt": usage['prompt_tokens'], "completion": usage['completion_tokens'], "total": usage['total_tokens']},
        )
    except Exception as error:
        error_message = str(error)
        if model['api_key']:
            error_message = error_message.replace(model['api_key'], '[已隐藏]')
        if image_items:
            error_message = error_message.replace(image_items[0]['url'], '[图片]')
        logger.warning("模型 %s 测试失败: %s", model_id, error_message[:1000])
        return jsonify(success=False, error=f'模型调用失败：{error_message[:500]}'), 502


# ==================== 安全认证和 OCS 接入 ====================

@app.route('/api/auth/status', methods=['GET'])
def auth_status():
    return jsonify(
        auth_enabled=True,
        setup_required=security_manager.setup_required,
        setup_available=setup_is_local(),
        admin_configured=bool(security_manager.credentials.get('key_hash')),
        answer_configured=security_manager.has_active_answer_tokens(),
    )


@app.route('/api/auth/setup', methods=['POST'])
def setup_auth():
    if not setup_is_local():
        return jsonify(error='首次设置请从服务所在电脑的 localhost 打开网页，或通过 OCS_ADMIN_TOKEN 初始化'), 403
    data = request.get_json(silent=True)
    try:
        security_manager.setup(data.get('token') if isinstance(data, dict) else None)
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except OSError:
        logger.exception('无法保存管理密码')
        return jsonify(error='无法保存管理密码，请检查文件权限'), 500
    return jsonify(success=True), 201


@app.route('/api/auth/verify', methods=['POST'])
def verify_auth():
    data = request.get_json(silent=True)
    token = data.get('api_key') if isinstance(data, dict) else None
    if token is not None and not isinstance(token, str):
        return jsonify(valid=False, error='管理密码格式无效'), 400
    failure = security_manager.authenticate(token or get_request_token(), 'admin')
    if failure:
        body, status = failure
        return jsonify(valid=False, **body), status
    return jsonify(valid=True)


@app.route('/api/auth/update-key', methods=['POST'])
@require_auth
def update_secret_key():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(success=False, error='无效的请求数据'), 400
    try:
        security_manager.change_token(data.get('new_key'), 'admin', current_token=get_request_token())
    except ValueError as error:
        return jsonify(success=False, error=str(error)), 400
    except OSError:
        logger.exception('无法保存管理密码')
        return jsonify(success=False, error='无法保存管理密码，请检查文件权限'), 500
    return jsonify(success=True, message='管理密码已更新')


@app.route('/api/auth/answer-token', methods=['PUT'])
@require_auth
def set_answer_token():
    data = request.get_json(silent=True)
    try:
        security_manager.change_token(data.get('token') if isinstance(data, dict) else None, 'answer',
                                      current_token=get_request_token())
    except ValueError as error:
        return jsonify(success=False, error=str(error)), 400
    except OSError:
        logger.exception('无法保存答题令牌')
        return jsonify(success=False, error='无法保存答题令牌，请检查文件权限'), 500
    return jsonify(success=True)


@app.route('/api/auth/answer-tokens', methods=['GET', 'POST'])
@require_auth
def manage_answer_tokens():
    if request.method == 'GET':
        return jsonify(tokens=security_manager.list_answer_tokens())

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='需要 JSON 请求对象'), 400
    try:
        record, secret = security_manager.save_answer_token(data)
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except OSError:
        logger.exception('无法创建答题令牌')
        return jsonify(error='无法保存答题令牌，请检查文件权限'), 500
    return jsonify(answer_token=record, token=secret), 201


@app.route('/api/auth/answer-tokens/<token_id>', methods=['PATCH', 'DELETE'])
@require_auth
def manage_answer_token(token_id):
    try:
        if request.method == 'DELETE':
            security_manager.delete_answer_token(token_id)
            return jsonify(success=True)
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error='需要 JSON 请求对象'), 400
        record, secret = security_manager.save_answer_token(data, token_id)
        result = {'answer_token': record}
        if secret is not None:
            result['token'] = secret
        return jsonify(result)
    except KeyError:
        return jsonify(error='答题令牌不存在'), 404
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except OSError:
        logger.exception('无法更新答题令牌')
        return jsonify(error='无法更新答题令牌，请检查文件权限'), 500


@app.route('/api/ocs/config', methods=['POST'])
@require_auth
def export_ocs_config():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='无效的请求数据'), 400
    token = data.get('token')
    token_id = data.get('token_id')
    matched_id = security_manager.find_answer_token(token)
    if matched_id is None or (token_id is not None and matched_id != token_id):
        return jsonify(error='令牌不匹配或已停用，请检查后重试'), 400

    name = data.get('name', 'OCS AI 题库')
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80 or not name.isprintable():
        return jsonify(error='题库名称需要 1 到 80 个字符'), 400

    base = http_url(data.get('base_url'))
    if not base or base.query:
        return jsonify(error='请输入服务的 HTTP 或 HTTPS 地址'), 400
    origin = f'{base.scheme}://{base.netloc}'
    base_path = base.path.rstrip('/')
    url = origin + base_path
    if not base_path.endswith('/api/answer'):
        url += '/api/answer'

    wrapper = {
        "name": name.strip(),
        "url": url,
        "method": "post",
        "type": "GM_xmlhttpRequest",
        "responseType": "json",
        "headers": {"Content-Type": "application/json", "X-API-Key": token},
        "data": {
            "question": {"handler": "return (env) => env.title || ''"},
            "options": {"handler": "return (env) => env.options || ''"},
            "type": {"handler": "return (env) => env.type || 'single'"},
            "images": {"handler": "return (env) => Array.isArray(env.images) ? env.images : []"},
            "suggestion_title": {"handler": "return (env) => env.suggestion_title || ''"},
            "suggestion_options": {"handler": "return (env) => env.suggestion_options || ''"},
        },
        "handler": "return (res) => res.success && Array.isArray(res.ocs_format) ? res.ocs_format : []",
    }
    return jsonify(config=[wrapper])


# ==================== 用户题库管理 API ====================

def _parse_optional_json_field(raw_value: str, label: str):
    if not raw_value:
        return None
    try:
        return json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise ValueError(f'{label} 不是有效的 JSON。') from exc


def _parse_optional_bool_field(raw_value: Optional[str]) -> Optional[bool]:
    if raw_value is None or raw_value == '' or str(raw_value).lower() == 'auto':
        return None
    text = str(raw_value).strip().lower()
    if text in ('true', '1', 'yes'):
        return True
    if text in ('false', '0', 'no'):
        return False
    return None


@app.route('/api/question-banks/settings', methods=['GET', 'PUT'])
@require_auth
def manage_question_bank_settings():
    if request.method == 'GET':
        return jsonify(settings=question_bank_manager.get_settings())
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error='需要 JSON 请求对象'), 400
    try:
        settings = question_bank_manager.update_settings(payload)
        return jsonify(success=True, settings=settings)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.route('/api/question-banks', methods=['GET', 'POST'])
@require_auth
def manage_question_banks():
    if request.method == 'GET':
        return jsonify(
            banks=question_bank_manager.list_banks(),
            summary=question_bank_manager.get_summary(),
            settings=question_bank_manager.get_settings(),
        )
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error='需要 JSON 请求对象'), 400
    try:
        bank = question_bank_manager.create_bank(
            payload.get('name', ''),
            description=payload.get('description', ''),
            source_filename='',
            source_format='manual',
            enabled=bool(payload.get('enabled', True)),
            priority=payload.get('priority', 0),
            question_threshold=payload.get('question_threshold'),
            option_threshold=payload.get('option_threshold'),
        )
        return jsonify(success=True, bank=bank), 201
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.route('/api/question-banks/<int:bank_id>', methods=['PUT', 'DELETE'])
@require_auth
def manage_question_bank(bank_id):
    if request.method == 'DELETE':
        if not question_bank_manager.delete_bank(bank_id):
            return jsonify(error='题库不存在'), 404
        return jsonify(success=True)

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error='需要 JSON 请求对象'), 400
    try:
        bank = question_bank_manager.update_bank(bank_id, payload)
        return jsonify(success=True, bank=bank)
    except KeyError:
        return jsonify(error='题库不存在'), 404
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.post('/api/question-banks/import/preview')
@require_auth
def preview_question_bank_import():
    uploaded = request.files.get('file')
    if not uploaded or not uploaded.filename:
        return jsonify(error='请选择要导入的题库文件'), 400
    try:
        raw = uploaded.read()
        sheet_name = (request.form.get('sheet_name') or '').strip() or None
        options_separator = (request.form.get('options_separator') or 'auto').strip()
        column_mapping = _parse_optional_json_field(request.form.get('column_mapping', ''), '列映射')
        has_header = _parse_optional_bool_field(request.form.get('has_header'))
        parsed = parse_question_bank_file(
            raw,
            uploaded.filename,
            sheet_name=sheet_name,
            column_mapping=column_mapping,
            options_separator=options_separator,
            has_header=has_header,
            settings=question_bank_manager.get_settings(),
        )
        parsed.pop('items', None)
        parsed['filename'] = uploaded.filename
        return jsonify(success=True, **parsed)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except Exception:
        logger.exception('预览题库文件失败')
        return jsonify(error='解析题库文件失败，请检查文件格式'), 500


@app.post('/api/question-banks/import')
@require_auth
def import_question_bank():
    uploaded = request.files.get('file')
    if not uploaded or not uploaded.filename:
        return jsonify(error='请选择要导入的题库文件'), 400
    try:
        raw = uploaded.read()
        sheet_name = (request.form.get('sheet_name') or '').strip() or None
        options_separator = (request.form.get('options_separator') or 'auto').strip()
        column_mapping = _parse_optional_json_field(request.form.get('column_mapping', ''), '列映射')
        has_header = _parse_optional_bool_field(request.form.get('has_header'))
        deduplicate = (request.form.get('deduplicate') or 'skip').strip()
        bank_id_raw = (request.form.get('bank_id') or '').strip()
        bank_id = int(bank_id_raw) if bank_id_raw else None
        bank_name = (request.form.get('bank_name') or '').strip() or None
        description = (request.form.get('description') or '').strip()
        priority_raw = (request.form.get('priority') or '0').strip()
        priority = int(priority_raw) if priority_raw else 0
        q_threshold = (request.form.get('question_threshold') or '').strip() or None
        o_threshold = (request.form.get('option_threshold') or '').strip() or None

        parsed = parse_question_bank_file(
            raw,
            uploaded.filename,
            sheet_name=sheet_name,
            column_mapping=column_mapping,
            options_separator=options_separator,
            has_header=has_header,
            settings=question_bank_manager.get_settings(),
        )
        result = question_bank_manager.import_items(
            parsed['items'],
            bank_id=bank_id,
            bank_name=bank_name,
            description=description,
            source_filename=uploaded.filename,
            source_format=parsed['detected_format'],
            deduplicate=deduplicate,
            question_threshold=q_threshold,
            option_threshold=o_threshold,
            priority=priority,
        )
        return jsonify(
            success=True,
            warnings=parsed['warnings'],
            detected_format=parsed['detected_format'],
            total_rows=parsed['total_rows'],
            **result,
        ), 201 if result['created_bank'] else 200
    except KeyError:
        return jsonify(error='目标题库不存在'), 404
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    except Exception:
        logger.exception('导入题库文件失败')
        return jsonify(error='导入题库失败，请检查文件格式'), 500


@app.post('/api/question-banks/test-match')
@require_auth
def test_question_bank_match():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error='需要 JSON 请求对象'), 400
    question = payload.get('question')
    if not isinstance(question, str) or not question.strip():
        return jsonify(error='请输入待测试的题目'), 400

    raw_type = payload.get('type', 'single')
    if isinstance(raw_type, str):
        raw_type_cf = raw_type.strip().lower()
        q_type = QUESTION_TYPES.get(int(raw_type_cf), 'single') if raw_type_cf.isdigit() else raw_type_cf
    elif isinstance(raw_type, int):
        q_type = QUESTION_TYPES.get(raw_type, 'single')
    else:
        q_type = 'single'
    if q_type == 'judgment':
        q_type = 'judgement'
    if q_type not in ('single', 'multiple', 'judgement', 'completion', 'unknown'):
        q_type = 'unknown'

    options = payload.get('options', [])
    if isinstance(options, str):
        options = [line.strip() for line in options.splitlines() if line.strip()]
    elif isinstance(options, list):
        options = [str(item).strip() for item in options if item is not None and str(item).strip()]
    else:
        options = []

    bank_id = payload.get('bank_id')
    if bank_id in ('', None):
        bank_id = None
    else:
        try:
            bank_id = int(bank_id)
        except (TypeError, ValueError):
            return jsonify(error='题库 ID 无效'), 400

    override_settings = payload.get('override_settings') if isinstance(payload.get('override_settings'), dict) else None
    try:
        result = question_bank_manager.match_question(
            question=question.strip(),
            options=options,
            q_type=q_type,
            has_images=bool(payload.get('has_images', False)),
            record_hit=False,
            ignore_enabled=True,
            bank_id=bank_id,
            override_settings=override_settings,
            top_k=5,
        )
        rag_references = [] if result.get('matched') else question_bank_manager.find_rag_references(
            question=question.strip(),
            options=options,
            q_type=q_type,
            has_images=bool(payload.get('has_images', False)),
            bank_id=bank_id,
            ignore_enabled=True,
        )
        return jsonify(success=True, rag_references=rag_references, **result)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.route('/api/question-banks/entries', methods=['GET', 'POST'])
@require_auth
def manage_question_bank_entries():
    if request.method == 'GET':
        bank_id_raw = request.args.get('bank_id', '').strip()
        bank_id = None
        if bank_id_raw:
            try:
                bank_id = int(bank_id_raw)
            except ValueError:
                return jsonify(error='题库 ID 无效'), 400
        page = request.args.get('page', default=1, type=int) or 1
        page_size = request.args.get('page_size', default=20, type=int) or 20
        search = request.args.get('search', '')
        q_type = request.args.get('type', '')
        return jsonify(question_bank_manager.list_entries(
            bank_id=bank_id, search=search, q_type=q_type, page=page, page_size=page_size,
        ))

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error='需要 JSON 请求对象'), 400
    try:
        bank_id = int(payload.get('bank_id'))
    except (TypeError, ValueError):
        return jsonify(error='请选择所属题库'), 400
    try:
        entry = question_bank_manager.add_entry(bank_id, payload)
        return jsonify(success=True, entry=entry), 201
    except KeyError:
        return jsonify(error='目标题库不存在'), 404
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.route('/api/question-banks/entries/<int:entry_id>', methods=['PUT', 'DELETE'])
@require_auth
def manage_question_bank_entry(entry_id):
    if request.method == 'DELETE':
        if not question_bank_manager.delete_entry(entry_id):
            return jsonify(error='题目不存在'), 404
        return jsonify(success=True)

    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify(error='需要 JSON 请求对象'), 400
    try:
        entry = question_bank_manager.update_entry(entry_id, payload)
        return jsonify(success=True, entry=entry)
    except KeyError:
        return jsonify(error='题目不存在'), 404
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@app.get('/api/question-banks/<int:bank_id>/export')
@require_auth
def export_question_bank(bank_id):
    from urllib.parse import quote
    export_format = (request.args.get('format') or 'json').strip().lower()
    try:
        bank, entries = question_bank_manager.export_bank(bank_id)
    except KeyError:
        return jsonify(error='题库不存在'), 404

    safe_name = re.sub(r'[\\/:*?"<>|\r\n]+', '_', bank['name']).strip() or f'bank_{bank_id}'
    if export_format == 'csv':
        buffer = io.StringIO(newline='')
        writer = csv.writer(buffer, lineterminator='\n')
        writer.writerow(['题型', '题目', '选项', '答案', '解析'])
        for entry in entries:
            writer.writerow([
                BANK_QUESTION_TYPE_LABELS.get(entry['q_type'], entry['q_type']),
                entry['question'],
                ' | '.join(entry['options']),
                entry['answer'],
                entry['explanation'],
            ])
        encoded_name = quote(f'{safe_name}.csv')
        response = make_response('\ufeff' + buffer.getvalue())
        response.headers['Content-Type'] = 'text/csv; charset=utf-8'
        response.headers['Content-Disposition'] = f"attachment; filename=\"bank_{bank_id}.csv\"; filename*=UTF-8''{encoded_name}"
        return response

    payload = {
        'name': bank['name'],
        'description': bank['description'],
        'questions': [
            {
                'type': entry['q_type'],
                'question': entry['question'],
                'options': entry['options'],
                'answer': entry['answer'],
                'explanation': entry['explanation'],
            }
            for entry in entries
        ],
    }
    encoded_name = quote(f'{safe_name}.json')
    response = make_response(json.dumps(payload, ensure_ascii=False, indent=2))
    response.headers['Content-Type'] = 'application/json; charset=utf-8'
    response.headers['Content-Disposition'] = f"attachment; filename=\"bank_{bank_id}.json\"; filename*=UTF-8''{encoded_name}"
    return response


@app.get('/api/question-banks/template')
@require_auth
def download_question_bank_template():
    template_format = (request.args.get('format') or 'csv').strip().lower()
    samples = [
        {
            'type': 'single',
            'question': '我国的首都是哪个城市？',
            'options': ['上海', '北京', '广州', '深圳'],
            'answer': '北京',
            'explanation': '中华人民共和国的首都是北京。',
        },
        {
            'type': 'multiple',
            'question': '以下属于直辖市的有？',
            'options': ['北京', '天津', '南京', '重庆'],
            'answer': '北京#天津#重庆',
            'explanation': '我国共有四个直辖市：北京、天津、上海、重庆。',
        },
        {
            'type': 'judgement',
            'question': '地球绕着太阳公转。',
            'options': ['正确', '错误'],
            'answer': '正确',
            'explanation': '',
        },
        {
            'type': 'completion',
            'question': '水的化学式是____。',
            'options': [],
            'answer': 'H2O',
            'explanation': '',
        },
    ]
    if template_format == 'json':
        response = make_response(json.dumps({'questions': samples}, ensure_ascii=False, indent=2))
        response.headers['Content-Type'] = 'application/json; charset=utf-8'
        response.headers['Content-Disposition'] = 'attachment; filename="question_bank_template.json"'
        return response

    buffer = io.StringIO(newline='')
    writer = csv.writer(buffer, lineterminator='\n')
    writer.writerow(['题型', '题目', '选项A', '选项B', '选项C', '选项D', '答案', '解析'])
    for item in samples:
        opts = item['options'] + [''] * (4 - len(item['options']))
        writer.writerow([
            BANK_QUESTION_TYPE_LABELS[item['type']],
            item['question'],
            *opts[:4],
            item['answer'],
            item['explanation'],
        ])
    response = make_response('\ufeff' + buffer.getvalue())
    response.headers['Content-Type'] = 'text/csv; charset=utf-8'
    response.headers['Content-Disposition'] = 'attachment; filename="question_bank_template.csv"'
    return response


# ==================== Vue SPA 静态文件服务 ====================

@app.route('/assets/<path:filename>')
def serve_assets(filename):
    """提供Vue打包后的静态资源"""
    dist_dir = os.path.join(os.path.dirname(__file__), 'dist', 'assets')
    return send_from_directory(dist_dir, filename)


@app.route('/', defaults={'path': ''})
@app.route('/<path:path>')
def serve_spa(path):
    """
    服务 Vue SPA 应用
    - 如果请求的是 API 路径，跳过（由其他路由处理）
    - 如果请求有时间戳参数 (?t=...)，作为延迟测试
    - 否则返回 Vue 应用的 index.html
    """
    # API 路径已经被上面的路由处理，这里不应该被触发
    if path.startswith('api/'):
        return jsonify({"error": "API endpoint not found"}), 404
    
    # 延迟测试（向后兼容旧的 OCS 脚本）
    timestamp = request.args.get('t', None)
    if timestamp and request.method in ['HEAD', 'GET']:
        response = make_response('', 200)
        response.headers['Content-Type'] = 'text/plain; charset=utf-8'
        response.headers['X-Service'] = 'OCS AI Answerer'
        response.headers['X-Version'] = SERVICE_VERSION
        
        try:
            client_timestamp = int(timestamp) / 1000
            server_timestamp = time.time()
            latency = (server_timestamp - client_timestamp) * 1000
            response.headers['X-Latency'] = f"{latency:.2f}ms"
        except (ValueError, TypeError):
            pass
        
        if request.method == 'GET':
            response.set_data('OK')
        
        return response
    
    # 服务 Vue SPA
    dist_dir = os.path.join(os.path.dirname(__file__), 'dist')
    index_file = os.path.join(dist_dir, 'index.html')
    
    # 如果 dist 目录不存在，提示需要构建前端
    if not os.path.exists(dist_dir) or not os.path.exists(index_file):
        return jsonify({
            "error": "前端应用未构建",
            "message": "请先构建前端应用：cd frontend && npm ci && npm run build"
        }), 503
    
    # 返回 Vue 应用的 index.html
    try:
        with open(index_file, 'r', encoding='utf-8') as f:
            html_content = f.read()
        response = make_response(html_content)
        response.headers['Content-Type'] = 'text/html; charset=utf-8'
        return response
    except Exception as e:
        logger.error(f"加载Vue应用失败: {str(e)}")
        return jsonify({"error": f"加载前端应用失败: {str(e)}"}), 500


@app.get('/config_legacy')
def config_panel_legacy():
    return redirect('/settings')


@app.get('/viewer_legacy')
def viewer_legacy():
    return redirect('/viewer')


@app.get('/docs_legacy')
def api_docs_legacy():
    return redirect('/docs')


if __name__ == '__main__':
    runtime = custom_model_manager.get_runtime_summary()
    browser_host = 'localhost' if HOST in ('0.0.0.0', '::') else HOST
    logger.info("OCS 题库工作台：http://%s:%s/", browser_host, PORT)
    if security_manager.setup_required:
        logger.info("打开本机工作台，设置自己的管理密码。")
    if not runtime['can_answer_any']:
        logger.info("%s", runtime['init_error'])
    if not (Path(__file__).parent / 'dist' / 'index.html').exists():
        logger.warning("请先在 frontend 目录执行 npm ci 和 npm run build。")
    app.run(host=HOST, port=PORT, debug=DEBUG)
