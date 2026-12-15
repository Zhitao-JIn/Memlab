"""host 入口适配层的边界校验与信封/错误双向转换辅助。"""

from __future__ import annotations

from typing import TypeVar

from pydantic import BaseModel, ValidationError

from memlab.adapters.host.errors import (
    WriteFlowError,
    WritePersistenceError,
    WriteTaskReferenceError,
)
from memlab.adapters.host.schemas import (
    MetadataPair as HostMetadataPair,
)
from memlab.adapters.host.schemas import (
    VerifyResultReq as HostVerifyResultReq,
)
from memlab.adapters.host.schemas import (
    VerifyResultResp as HostVerifyResultResp,
)
from memlab.adapters.host.schemas import (
    WriteDetailReq as HostWriteDetailReq,
)
from memlab.adapters.host.schemas import (
    WriteDetailResp as HostWriteDetailResp,
)
from memlab.adapters.host.schemas import (
    WriteResultReq as HostWriteResultReq,
)
from memlab.adapters.host.schemas import (
    WriteResultResp as HostWriteResultResp,
)
from memlab.adapters.host.schemas import (
    WriteTaskReq as HostWriteTaskReq,
)
from memlab.adapters.host.schemas import (
    WriteTaskResp as HostWriteTaskResp,
)
from memlab.facade import (
    FacadeInvalidFieldError,
    FacadeTaskNotFoundError,
    FacadeWriteError,
)
from memlab.facade.schemas import (
    FacadeFailure,
    FacadeUsage,
)
from memlab.facade.schemas import (
    MetadataPair as FacadeMetadataPair,
)
from memlab.facade.schemas import (
    VerifyResultReq as FacadeVerifyResultReq,
)
from memlab.facade.schemas import (
    VerifyResultResp as FacadeVerifyResultResp,
)
from memlab.facade.schemas import (
    WriteDetailReq as FacadeWriteDetailReq,
)
from memlab.facade.schemas import (
    WriteDetailResp as FacadeWriteDetailResp,
)
from memlab.facade.schemas import (
    WriteResultReq as FacadeWriteResultReq,
)
from memlab.facade.schemas import (
    WriteResultResp as FacadeWriteResultResp,
)
from memlab.facade.schemas import (
    WriteTaskReq as FacadeWriteTaskReq,
)
from memlab.facade.schemas import (
    WriteTaskResp as FacadeWriteTaskResp,
)

_ReqT = TypeVar("_ReqT", bound=BaseModel)


def _extract_clean_attrs(model_obj: object, expected_model: type[BaseModel]) -> dict[str, object]:
    """检查模型实例是否存在 extra 或 model_copy 注入的禁填属性，并返回干净属性字典。"""
    extras = getattr(model_obj, "__pydantic_extra__", None)
    if isinstance(extras, dict) and extras:
        first_extra = next(iter(extras))
        raise FacadeInvalidFieldError(
            f"Forbidden extra field {first_extra!r} on {expected_model.__name__}",
            field=str(first_extra) if str(first_extra).strip() else None,
        )
    allowed_fields = set(expected_model.model_fields.keys())
    raw_attrs = dict(vars(model_obj))
    unexpected = [key for key in raw_attrs if key not in allowed_fields]
    if unexpected:
        first_key = str(unexpected[0])
        raise FacadeInvalidFieldError(
            f"Forbidden field {first_key!r} on {expected_model.__name__}",
            field=first_key if first_key.strip() else None,
        )
    return raw_attrs


def _revalidate_metadata_items(raw_metadata: object) -> list[dict[str, object]]:
    """逐项剥离并校验嵌套 MetadataPair，防止 model_copy 绕过嵌套字段校验。"""
    if not isinstance(raw_metadata, (tuple, list)):
        raise FacadeInvalidFieldError("metadata must be a tuple of MetadataPair", field="metadata")
    cleaned: list[dict[str, object]] = []
    for item in raw_metadata:
        if not isinstance(item, FacadeMetadataPair):
            raise FacadeInvalidFieldError(
                "Each metadata item must be a MetadataPair",
                field="metadata",
            )
        cleaned.append(_extract_clean_attrs(item, FacadeMetadataPair))
    return cleaned


def _revalidate_boundary_request(req: object, expected_type: type[_ReqT]) -> _ReqT:
    """在方法边界重新校验请求及嵌套模型，拦截 model_construct/model_copy 注入的非法字段。"""
    if not isinstance(req, expected_type):
        raise FacadeInvalidFieldError(
            f"Expected {expected_type.__name__} instance",
        )
    try:
        raw_attrs = _extract_clean_attrs(req, expected_type)
        if "metadata" in raw_attrs:
            raw_attrs["metadata"] = _revalidate_metadata_items(raw_attrs["metadata"])
        return expected_type.model_validate(raw_attrs)
    except FacadeInvalidFieldError:
        raise
    except (ValidationError, TypeError, ValueError, AttributeError) as exc:
        field_name: str | None = None
        if isinstance(exc, ValidationError):
            errors = exc.errors()
            if errors and errors[0].get("loc"):
                first_loc = str(errors[0]["loc"][0])
                if first_loc.strip():
                    field_name = first_loc
        raise FacadeInvalidFieldError(
            f"Invalid {expected_type.__name__} fields",
            field=field_name,
        ) from exc


def to_host_write_task_req(req: FacadeWriteTaskReq) -> HostWriteTaskReq:
    """校验公开 WriteTaskReq 边界并转换为内部 WriteTaskReq 信封。"""
    validated = _revalidate_boundary_request(req, FacadeWriteTaskReq)
    return HostWriteTaskReq(
        text=validated.text,
        scope=validated.scope,
        parent_task_id=validated.parent_task_id,
        occurred_at=validated.occurred_at,
        metadata=tuple(
            HostMetadataPair(key=item.key, value=item.value) for item in validated.metadata
        ),
        payload_json=validated.payload_json,
    )


def to_host_write_detail_req(req: FacadeWriteDetailReq) -> HostWriteDetailReq:
    """校验公开 WriteDetailReq 边界并转换为内部 WriteDetailReq 信封。"""
    validated = _revalidate_boundary_request(req, FacadeWriteDetailReq)
    return HostWriteDetailReq(
        task_id=validated.task_id,
        text=validated.text,
        occurred_at=validated.occurred_at,
        metadata=tuple(
            HostMetadataPair(key=item.key, value=item.value) for item in validated.metadata
        ),
        payload_json=validated.payload_json,
    )


def to_facade_write_task_resp(resp: HostWriteTaskResp) -> FacadeWriteTaskResp:
    """将内部 WriteTaskResp 信封转换为公开 WriteTaskResp。"""
    error = (
        FacadeFailure(code="STATE_UPDATE_FAILED", message=resp.state_error)
        if resp.state_error is not None
        else None
    )
    return FacadeWriteTaskResp(
        task_id=resp.task_id,
        usage=FacadeUsage(
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
        ),
        error=error,
    )


def to_facade_write_detail_resp(resp: HostWriteDetailResp) -> FacadeWriteDetailResp:
    """将内部 WriteDetailResp 信封转换为公开 WriteDetailResp。"""
    return FacadeWriteDetailResp(accepted=resp.accepted)


def to_host_write_result_req(req: FacadeWriteResultReq) -> HostWriteResultReq:
    """校验公开 WriteResultReq 边界并转换为内部 WriteResultReq 信封。"""
    validated = _revalidate_boundary_request(req, FacadeWriteResultReq)
    return HostWriteResultReq(
        task_id=validated.task_id,
        estimated_result=validated.estimated_result,
        estimated_reason=validated.estimated_reason,
        occurred_at=validated.occurred_at,
        metadata=tuple(
            HostMetadataPair(key=item.key, value=item.value) for item in validated.metadata
        ),
        payload_json=validated.payload_json,
    )


def to_host_verify_result_req(req: FacadeVerifyResultReq) -> HostVerifyResultReq:
    """校验公开 VerifyResultReq 边界并转换为内部 VerifyResultReq 信封。"""
    validated = _revalidate_boundary_request(req, FacadeVerifyResultReq)
    return HostVerifyResultReq(
        task_id=validated.task_id,
        verified_result=validated.verified_result,
        verified_reason=validated.verified_reason,
        verifier=validated.verifier,
        occurred_at=validated.occurred_at,
        metadata=tuple(
            HostMetadataPair(key=item.key, value=item.value) for item in validated.metadata
        ),
        payload_json=validated.payload_json,
    )


def to_facade_write_result_resp(resp: HostWriteResultResp) -> FacadeWriteResultResp:
    """将内部 WriteResultResp 信封转换为公开 WriteResultResp。"""
    error = (
        FacadeFailure(code=resp.error.code, message=resp.error.message)
        if resp.error is not None
        else None
    )
    return FacadeWriteResultResp(
        accepted=resp.accepted,
        usage=FacadeUsage(
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
        ),
        error=error,
    )


def to_facade_verify_result_resp(resp: HostVerifyResultResp) -> FacadeVerifyResultResp:
    """将内部 VerifyResultResp 信封转换为公开 VerifyResultResp。"""
    error = (
        FacadeFailure(code=resp.error.code, message=resp.error.message)
        if resp.error is not None
        else None
    )
    return FacadeVerifyResultResp(
        accepted=resp.accepted,
        usage=FacadeUsage(
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
        ),
        error=error,
    )


def translate_write_flow_error(exc: WriteFlowError) -> FacadeTaskNotFoundError | FacadeWriteError:
    """将编排层具名错误翻译为公开 facade 异常。"""
    if isinstance(exc, WriteTaskReferenceError):
        return FacadeTaskNotFoundError(exc.task_id, field=exc.field)
    if isinstance(exc, WritePersistenceError):
        return FacadeWriteError(exc.message)
    return FacadeWriteError(exc.message)
