import logging
import os
from collections.abc import Sequence

from mcp.types import EmbeddedResource, ImageContent, TextContent, Tool
from pydantic import BaseModel, Field, ValidationError

from mcp_kipris.kipris.abc import ToolHandler
from mcp_kipris.kipris.api.korean.righter_search_api import PatentRighterSearchAPI

logger = logging.getLogger("mcp-kipris")

api_key = os.getenv("KIPRIS_API_KEY")

if not api_key:
    raise ValueError("KIPRIS_API_KEY environment variable required.")


class PatentRighterSearchArgs(BaseModel):
    righter_name: str = Field(..., description="Righter name, it must be filled")
    docs_start: int = Field(1, description="Start index for documents, default is 1")
    docs_count: int = Field(10, description="Number of documents to return, default is 10")
    desc_sort: bool = Field(True, description="Sort in descending order")
    sort_spec: str = Field("AD", description="Sort specification")


class PatentRighterSearchTool(ToolHandler):
    def __init__(self):
        super().__init__("patent_righter_search")
        self.api = PatentRighterSearchAPI(api_key=api_key)
        self.description = "Search patents by right holder name (권리자), distinct from applicant (출원인)"

    def get_tool_description(self) -> Tool:
        return Tool(
            name=self.name,
            description=self.description,
            inputSchema={
                "type": "object",
                "properties": {
                    "righter_name": {"type": "string", "description": "권리자 이름"},
                    "docs_start": {"type": "integer", "description": "검색 시작 위치 (기본값: 1)"},
                    "docs_count": {"type": "integer", "description": "검색 결과 수 (기본값: 10)"},
                    "desc_sort": {"type": "boolean", "description": "내림차순 정렬 여부 (기본값: true)"},
                    "sort_spec": {
                        "type": "string",
                        "description": "정렬 기준 필드 (PD-공고일자, AD-출원일자, GD-등록일자, OPD-공개일자)",
                        "enum": ["PD", "AD", "GD", "OPD"],
                        "default": "AD",
                    },
                },
                "required": ["righter_name"],
            },
            metadata={
                "usage_hint": "권리자(특허권자)의 이름으로 한국 특허를 검색하고 요약 정보를 제공합니다. 출원인과는 다릅니다.",
                "example_user_queries": [
                    "삼성전자가 권리자인 특허 보여줘",
                    "LG화학이 특허권자인 특허 5건 알려줘",
                    "현대모비스가 특허권을 보유한 특허를 찾아줘",
                    "특허권자가 네이버인 특허 목록 알려줘",
                ],
                "preferred_response_style": (
                    "권리자, 출원일자, 발명의 명칭, 출원번호를 포함하여 최근 순으로 표 형태로 정리해주세요. "
                    "간결하고 이해하기 쉽게 응답해 주세요."
                ),
            },
        )

    #: Fallback note, used only when KIPRIS sent no total for this response. The
    #: legacy openapi/rest family reports its total at
    #: response.body.items.TotalSearchCount (confirmed live), not at response.count
    #: like the getAdvancedSearch family, and ABSKiprisAPI reads both. Never present
    #: the row count as a total: see ToolHandler.reported_total().
    _NO_TOTAL_COUNT_NOTE = "※ 이 KIPRIS 엔드포인트는 totalCount를 제공하지 않아 전체 검색결과 수는 확인할 수 없습니다."

    def _format_result(self, response, docs_count: int) -> Sequence[TextContent]:
        total = self.reported_total(response)
        if response.empty:
            suffix = f" (총 검색결과: {total}건)" if total is not None else f"\n{self._NO_TOTAL_COUNT_NOTE}"
            return [TextContent(type="text", text=f"검색 결과가 없습니다.{suffix}")]

        summary_df = response[["ApplicationNumber", "ApplicationDate", "InventionName", "RegistrationStatus"]].copy()
        if total is not None:
            header = f"총 검색결과: {total}건 (표시: {len(summary_df)}건, 요청: {docs_count}건)\n\n"
        else:
            header = f"표시: {len(summary_df)}건 (요청: {docs_count}건)\n{self._NO_TOTAL_COUNT_NOTE}\n\n"
        return [TextContent(type="text", text=header + self.format_table(summary_df))]

    def run_tool(self, args: dict) -> Sequence[TextContent | ImageContent | EmbeddedResource]:
        try:
            validated_args = PatentRighterSearchArgs(**args)
            logger.info(f"righter_name: {validated_args.righter_name}")

            response = self.api.sync_search(
                rightHoler=validated_args.righter_name,
                docs_start=validated_args.docs_start,
                docs_count=validated_args.docs_count,
                desc_sort=validated_args.desc_sort,
                sort_spec=validated_args.sort_spec,
            )

            return self._format_result(response, validated_args.docs_count)

        except ValidationError as e:
            logger.error(f"Validation error: {str(e)}")
            return [TextContent(type="text", text=f"입력값 검증 오류: {str(e)}")]
        except Exception as e:
            logger.error(f"Error occurred: {str(e)}")
            return [TextContent(type="text", text=f"오류가 발생했습니다: {str(e)}")]

    async def run_tool_async(self, args: dict) -> Sequence[TextContent | ImageContent | EmbeddedResource]:
        """권리자 검색 비동기 실행 메서드"""
        try:
            validated_args = PatentRighterSearchArgs(**args)
            logger.info(f"righter_name: {validated_args.righter_name}")

            # 기존 API 클래스를 asyncio.to_thread로 비동기적으로 호출
            response = await self.api.async_search(
                rightHoler=validated_args.righter_name,
                docs_start=validated_args.docs_start,
                docs_count=validated_args.docs_count,
                desc_sort=validated_args.desc_sort,
                sort_spec=validated_args.sort_spec,
            )

            return self._format_result(response, validated_args.docs_count)

        except ValidationError as e:
            logger.error(f"Validation error: {str(e)}")
            return [TextContent(type="text", text=f"입력값 검증 오류: {str(e)}")]
        except Exception as e:
            logger.error(f"Error occurred: {str(e)}")
            return [TextContent(type="text", text=f"오류가 발생했습니다: {str(e)}")]
