# The agent is an API-first backend with swappable clients

The LangGraph agent runs as a backend service behind an HTTP API (with streaming replies), and Streamlit is only the first client of that API. We chose this over having Streamlit import the agent directly so the front end can later be replaced by Flutter, React Native, native iOS or Tauri without touching the agent; the cost is a few hours of extra setup now. A Python agent cannot run inside an iOS app, so any mobile client needs this separation anyway.
