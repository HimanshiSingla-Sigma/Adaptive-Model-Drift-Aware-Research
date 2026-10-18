"""AMDA Configuration Loader.

Loads YAML configuration files into validated typed configuration models.
Supports PyYAML when installed, with an integrated fallback YAML parser
to guarantee zero external dependency execution when needed.
"""

from __future__ import annotations
import re
from pathlib import Path
from typing import Any, Dict, List, Union

from .validation import ProtocolConfig, DatasetConfig, PolicyConfig


def _parse_scalar(val: str) -> Any:
    val = val.strip()
    if val == "" or val.lower() == "null" or val == "~":
        return None
    if val.lower() in ("true", "yes", "on"):
        return True
    if val.lower() in ("false", "no", "off"):
        return False
    # Check int
    try:
        return int(val)
    except ValueError:
        pass
    # Check float / scientific
    try:
        return float(val)
    except ValueError:
        pass
    # Strip quotes if string is quoted
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        return val[1:-1]
    # Check inline list: [a, b, c]
    if val.startswith("[") and val.endswith("]"):
        items = [x.strip() for x in val[1:-1].split(",") if x.strip()]
        return [_parse_scalar(x) for x in items]
    # Check inline dict: {a: 1, b: 2}
    if val.startswith("{") and val.endswith("}"):
        pairs = [x.strip() for x in val[1:-1].split(",") if x.strip()]
        d = {}
        for p in pairs:
            if ":" in p:
                k, v = p.split(":", 1)
                d[_parse_scalar(k)] = _parse_scalar(v)
        return d
    return val


def _fallback_yaml_parse(text: str) -> Dict[str, Any]:
    """Lightweight, robust indentation-based YAML parser for AMDA configuration files."""
    lines = text.split("\n")
    cleaned = []
    for line in lines:
        # strip comments
        without_comment = re.split(r"(?<!\\)#", line)[0]
        if without_comment.strip():
            indent = len(without_comment) - len(without_comment.lstrip())
            cleaned.append((indent, without_comment.strip()))

    def parse_block(index: int, expected_indent: int):
        # Determine if this block is a list or a dict
        if index >= len(cleaned):
            return {}, index

        first_indent, first_line = cleaned[index]
        if first_indent < expected_indent:
            return None, index

        if first_line.startswith("-"):
            # List block
            result_list = []
            while index < len(cleaned):
                indent, line = cleaned[index]
                if indent < expected_indent:
                    break
                if indent == expected_indent and line.startswith("-"):
                    item_content = line[1:].strip()
                    index += 1
                    if item_content == "":
                        # Next lines are nested under list item
                        nested_val, index = parse_block(index, expected_indent + 2)
                        result_list.append(nested_val)
                    elif ":" in item_content and not (item_content.startswith("[") or item_content.startswith("{")):
                        # First pair of a dict inside a list item
                        k, v = item_content.split(":", 1)
                        k = _parse_scalar(k)
                        v_str = v.strip()
                        sub_dict = {}
                        if v_str:
                            sub_dict[k] = _parse_scalar(v_str)
                        else:
                            sub_val, index = parse_block(index, expected_indent + 2)
                            sub_dict[k] = sub_val
                        # Parse additional keys at item indent
                        while index < len(cleaned):
                            s_indent, s_line = cleaned[index]
                            if s_indent <= expected_indent or s_line.startswith("-"):
                                break
                            if ":" in s_line:
                                sk, sv = s_line.split(":", 1)
                                sk = _parse_scalar(sk)
                                sv_str = sv.strip()
                                index += 1
                                if sv_str:
                                    sub_dict[sk] = _parse_scalar(sv_str)
                                else:
                                    child_val, index = parse_block(index, s_indent + 2)
                                    sub_dict[sk] = child_val
                            else:
                                break
                        result_list.append(sub_dict)
                    else:
                        result_list.append(_parse_scalar(item_content))
                else:
                    break
            return result_list, index
        else:
            # Dict block
            result_dict = {}
            while index < len(cleaned):
                indent, line = cleaned[index]
                if indent < expected_indent:
                    break
                if indent == expected_indent:
                    if ":" in line:
                        k, v = line.split(":", 1)
                        key = _parse_scalar(k)
                        val_str = v.strip()
                        index += 1
                        if val_str:
                            result_dict[key] = _parse_scalar(val_str)
                        else:
                            # Nested structure
                            nested_val, index = parse_block(index, indent + 2)
                            result_dict[key] = nested_val
                    else:
                        index += 1
                else:
                    break
            return result_dict, index

    parsed, _ = parse_block(0, 0)
    return parsed or {}


def load_yaml_config(file_path: Union[str, Path]) -> Dict[str, Any]:
    """Loads a YAML config file with PyYAML if available, else uses fallback parser."""
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Configuration file not found: {path}")

    with open(path, "r", encoding="utf-8") as f:
        content = f.read()

    try:
        import yaml  # type: ignore
        data = yaml.safe_load(content)
        if isinstance(data, dict):
            return data
    except ImportError:
        pass

    return _fallback_yaml_parse(content)


def load_protocol(path: Union[str, Path] = "protocol_v1.yaml") -> ProtocolConfig:
    """Loads and validates the immutable AMDA protocol specification."""
    data = load_yaml_config(path)
    return ProtocolConfig.from_dict(data)


def load_dataset_config(dataset_name_or_path: Union[str, Path]) -> DatasetConfig:
    """Loads a dataset configuration by name or direct file path."""
    p = Path(dataset_name_or_path)
    if not p.exists():
        candidate = Path("configs/datasets") / f"{dataset_name_or_path}.yaml"
        if candidate.exists():
            p = candidate
        else:
            raise FileNotFoundError(f"Dataset config '{dataset_name_or_path}' not found at {p} or {candidate}")

    data = load_yaml_config(p)
    return DatasetConfig.from_dict(data)


def load_policy_config(policy_name_or_path: Union[str, Path]) -> PolicyConfig:
    """Loads a policy configuration by name or direct file path."""
    p = Path(policy_name_or_path)
    if not p.exists():
        candidate = Path("configs/policies") / f"{policy_name_or_path}.yaml"
        if candidate.exists():
            p = candidate
        else:
            raise FileNotFoundError(f"Policy config '{policy_name_or_path}' not found at {p} or {candidate}")

    data = load_yaml_config(p)
    return PolicyConfig.from_dict(data)
