"""AMDA Base Schema and Serialization Layer.

Provides transparent compatibility with Pydantic v2 when available,
and a robust typed fallback when executing in minimal runtime environments.
"""

from __future__ import annotations
import json
from dataclasses import dataclass, asdict, is_dataclass
from typing import Any, Dict, Optional

try:
    from pydantic import BaseModel as _PydanticBaseModel, Field  # type: ignore

    class AMDABaseModel(_PydanticBaseModel):
        class Config:
            from_attributes = True
            populate_by_name = True
            arbitrary_types_allowed = True

        def to_dict(self) -> Dict[str, Any]:
            if hasattr(self, "model_dump"):
                return self.model_dump()
            return self.dict()

        def to_json(self) -> str:
            if hasattr(self, "model_dump_json"):
                return self.model_dump_json()
            return json.dumps(self.dict(), default=str)

except ImportError:
    # Minimal typed fallback model
    class AMDABaseModel:
        def __init__(self, **kwargs):
            for k, v in kwargs.items():
                setattr(self, k, v)

        def to_dict(self) -> Dict[str, Any]:
            res = {}
            for k, v in self.__dict__.items():
                if not k.startswith("_"):
                    if isinstance(v, AMDABaseModel):
                        res[k] = v.to_dict()
                    elif isinstance(v, list):
                        res[k] = [x.to_dict() if isinstance(x, AMDABaseModel) else x for x in v]
                    elif is_dataclass(v):
                        res[k] = asdict(v)
                    else:
                        res[k] = v
            return res

        def to_json(self) -> str:
            return json.dumps(self.to_dict(), default=str)

        def __repr__(self) -> str:
            attrs = ", ".join(f"{k}={v!r}" for k, v in self.to_dict().items())
            return f"{self.__class__.__name__}({attrs})"

    def Field(default=None, default_factory=None, description=""):
        if default_factory is not None:
            return default_factory()
        return default
