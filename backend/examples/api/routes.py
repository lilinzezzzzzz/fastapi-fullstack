from collections.abc import AsyncGenerator

import anyio
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core import AppException, errors
from app.schemas import BaseResponse
from libs.api_response import ResponsePayload, success_response
from libs.logger import logger

router = APIRouter(prefix="/test", tags=["public test"])


class TestValidationRequest(BaseModel):
    """测试请求验证的 Schema"""

    name: str = Field(..., min_length=2, max_length=20, description="名称，2-20个字符")
    age: int = Field(..., ge=0, le=150, description="年龄，0-150")
    email: str = Field(..., pattern=r"^[\w\.-]+@[\w\.-]+\.\w+$", description="邮箱格式")


@router.post(
    "/test_validation_error",
    response_model=BaseResponse[TestValidationRequest],
    summary="申请信息校验",
)
async def test_validation_error(req: TestValidationRequest) -> ResponsePayload:
    """字段校验通过后，示例业务仅接受成年申请。"""
    if req.age < 18:
        raise AppException(errors.UnprocessableEntity, message="申请人须年满 18 岁")
    return success_response(data=req.model_dump())


protected = APIRouter(prefix="/user")
internal = APIRouter(prefix="/demo")


@protected.get("/hello-world", response_model=BaseResponse[None])
async def hello_world() -> ResponsePayload:
    return success_response()


@internal.get("/ping", response_model=BaseResponse[None])
async def ping() -> ResponsePayload:
    return success_response()


@router.get("/events", summary="可观测的 SSE 心跳与断连演示")
async def stream_events() -> StreamingResponse:
    """立即发送首事件，随后定时发送注释心跳。断连或停机时结束当前生成器。"""

    async def events() -> AsyncGenerator[str, None]:
        completed = False
        try:
            yield "event: started\ndata: ready\n\n"
            for _ in range(8):
                await anyio.sleep(0.25)
                yield ": heartbeat\n\n"
            yield "event: done\ndata: complete\n\n"
            completed = True
        finally:
            logger.info(
                "demo.sse.closed result={}", "complete" if completed else "cancelled"
            )

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store"},
    )
