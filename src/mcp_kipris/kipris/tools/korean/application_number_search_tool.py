import logging
import os
from collections.abc import Sequence

from mcp.types import TextContent, Tool
from pydantic import BaseModel, Field, ValidationError

from mcp_kipris.kipris.abc import ToolHandler
from mcp_kipris.kipris.api.korean.application_number_search_api import PatentApplicationNumberSearchAPI

logger = logging.getLogger("mcp-kipris")
api_key = os.getenv("KIPRIS_API_KEY")

if not api_key:
    raise ValueError("KIPRIS_API_KEY environment variable required.")


class PatentApplicationNumberSearchArgs(BaseModel):
    application_number: str = Field(..., description="Application number, it must be filled")
    docs_start: int = Field(1, description="Start index for documents, default is 1")
    docs_count: int = Field(10, description="Number of documents to return, default is 10")
    desc_sort: bool = Field(
        True,
        description="Sort in descending order; default is True, when True, sort by descending order.it mean latest date first.",
    )
    sort_spec: str = Field(
        "AD",
        description="Field to sort by; default is 'AD'(PD-공고일자, AD-출원일자, GD-등록일자, OPD-공개일자, FD-국제출원일자, FOD-국제공개일자, RD-우선권주장일자)",
    )


class PatentApplicationNumberSearchTool(ToolHandler):
    def __init__(self):
        super().__init__("patent_application_number_search")
        self.api = PatentApplicationNumberSearchAPI(api_key=api_key)
        self.description = "Patent search by application number, this tool is for korean patent search"

    def get_tool_description(self) -> Tool:
        logger.info(f"get_tool_description: {self.name}")
        tool = Tool(
            name=self.name,
            description=self.description,
            inputSchema={
                "type": "object",
                "properties": {
                    "application_number": {"type": "string", "description": "출원번호"},
                    "docs_start": {"type": "integer", "description": "검색 시작 위치 (기본값: 1)"},
                    "docs_count": {"type": "integer", "description": "검색 결과 수 (기본값: 10)"},
                    "desc_sort": {"type": "boolean", "description": "내림차순 정렬 여부 (기본값: true)"},
                    "sort_spec": {
                        "type": "string",
                        "description": "정렬 기준 필드",
                        "enum": ["PD", "AD", "GD", "OPD", "FD", "FOD", "RD"],
                        "default": "AD",
                    },
                },
                "required": ["application_number"],
            },
        )
        logger.info(f"get_tool_description: {tool}")
        return tool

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
            return [TextContent(type="text", text=f"there is no result{suffix}")]

        summary_df = response[["ApplicationNumber", "ApplicationDate", "InventionName", "Applicant"]].copy()
        if total is not None:
            header = f"총 검색결과: {total}건 (표시: {len(summary_df)}건, 요청: {docs_count}건)\n\n"
        else:
            header = f"표시: {len(summary_df)}건 (요청: {docs_count}건)\n{self._NO_TOTAL_COUNT_NOTE}\n\n"
        return [TextContent(type="text", text=header + self.format_table(summary_df))]

    def run_tool(self, args: dict) -> Sequence[TextContent]:
        try:
            validated_args = PatentApplicationNumberSearchArgs(**args)
            validated_args.application_number = validated_args.application_number.replace("-", "")
            logger.info(f"Searching for application number: {validated_args.application_number}")

            response = self.api.sync_search(
                application_number=validated_args.application_number,
                docs_count=validated_args.docs_count,
                docs_start=validated_args.docs_start,
                sort_spec=validated_args.sort_spec,
                desc_sort=validated_args.desc_sort,
            )

            return self._format_result(response, validated_args.docs_count)

        except ValidationError as e:
            logger.error(f"Validation error: {str(e)}")
            return [TextContent(type="text", text=f"입력값 검증 오류: {str(e)}")]
        except Exception as e:
            logger.error(f"Error occurred: {str(e)}")
            return [TextContent(type="text", text=f"오류가 발생했습니다: {str(e)}")]

    async def run_tool_async(self, args: dict) -> Sequence[TextContent]:
        try:
            validated_args = PatentApplicationNumberSearchArgs(**args)
            validated_args.application_number = validated_args.application_number.replace("-", "")
            logger.info(f"Searching for application number: {validated_args.application_number}")

            response = await self.api.async_search(
                application_number=validated_args.application_number,
                docs_count=validated_args.docs_count,
                docs_start=validated_args.docs_start,
                sort_spec=validated_args.sort_spec,
                desc_sort=validated_args.desc_sort,
            )

            return self._format_result(response, validated_args.docs_count)
        except ValidationError as e:
            logger.error(f"Validation error: {str(e)}")
            return [TextContent(type="text", text=f"입력값 검증 오류: {str(e)}")]
        except Exception as e:
            logger.error(f"Error occurred: {str(e)}")
            return [TextContent(type="text", text=f"오류가 발생했습니다: {str(e)}")]
