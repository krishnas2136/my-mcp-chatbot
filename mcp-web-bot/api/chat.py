from http.server import BaseHTTPRequestHandler
import json
import os
import asyncio
from google import genai
from mcp import ClientSession
from mcp.client.sse import sse_client

async def fetch_from_mcp(query: str, mcp_url: str) -> str:
    """Connects to the remote/tunneled MCP server and searches local files."""
    async with sse_client(mcp_url) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("search_documents", arguments={"keyword": query})
            if result.content and len(result.content) > 0:
                return result.content[0].text
    return ""

class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            content_length = int(self.headers.get('Content-Length', 0))
            body = json.loads(self.rfile.read(content_length).decode('utf-8'))
            user_message = body.get("message", "").strip()

            if not user_message:
                self._send_json(400, {"error": "Message cannot be empty"})
                return

            api_key = os.environ.get("GEMINI_API_KEY")
            if not api_key:
                self._send_json(500, {"error": "GEMINI_API_KEY is not configured in Vercel."})
                return

            mcp_url = os.environ.get("MCP_SERVER_URL", "").strip()
            mcp_context = ""
            source_label = "Mode: General Gemini Chat"

            # Agar MCP_SERVER_URL set hai, to pehle local MCP folder se data check karein
            if mcp_url:
                try:
                    mcp_context = asyncio.run(fetch_from_mcp(user_message, mcp_url))
                    if mcp_context:
                        source_label = "Source: Connected Local MCP Folder"
                except Exception as mcp_err:
                    source_label = f"Mode: General Chat (MCP Offline)"

            # Gemini Client initialize karein
            client = genai.Client(api_key=api_key)

            if mcp_context:
                prompt = (
                    "You are a helpful personal AI assistant. Answer the user's question naturally. "
                    "Use the following live context retrieved from the user's local MCP folder if relevant:\n\n"
                    f"--- LOCAL MCP FILES CONTEXT ---\n{mcp_context}\n-------------------------------\n\n"
                    f"User Question: {user_message}"
                )
            else:
                prompt = (
                    "You are a friendly, helpful personal AI assistant. "
                    f"Answer the user naturally:\n\nUser: {user_message}"
                )

            response = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=prompt
            )

            self._send_json(200, {
                "reply": response.text,
                "source": source_label
            })

        except Exception as e:
            self._send_json(500, {"error": str(e)})

    def _send_json(self, status_code, payload):
        self.send_response(status_code)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode('utf-8'))