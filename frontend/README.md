# fastapi-fullstack 前端预留目录

前端将通过公开 HTTP API 与后端协作，接口类型可由 OpenAPI 生成。当前没有前端代码或构建步骤，
运行[后端](../backend/README.md)无需 Node.js。前端技术示例在选定技术栈后放入本目录的 `examples/`。

接入时以目标应用的 OpenAPI 为准。默认开发模板在 `/openapi.json` 提供接口描述，生产配置可禁用。
核心认证与响应字段见[后端接口说明](../backend/README.md#api-与认证)。[示例应用](../backend/examples/README.md)
各有独立地址和会话，不能把示例路径或登录令牌当作核心接口的一部分。
