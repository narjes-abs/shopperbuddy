# Chat replies stream as Server-Sent Events

Status: Proposed (written while the owner was away, 2026-11-21; accept or replace)

The API streams each reply as Server-Sent Events on `POST /conversations/{id}/messages`: `token` events carry text chunks, then one `done` event (or one `error` event) ends the stream. We chose SSE over WebSockets because a reply is one-way and SSE is plain HTTP that curl, Streamlit, browsers and mobile clients all read without extra libraries; and over a LangGraph server because the course review needs an API shape we own and can explain. The cost is no server-to-client push outside a request, which no planned feature needs.
