import os
import asyncio
from pathlib import Path
from flask import Flask, request, jsonify, send_file
from google import genai
from mcp import ClientSession
from mcp.client.sse import sse_client

app = Flask(__name__)

# Finding the root folder and setting the path for index.html
BASE_DIR = Path(__file__).resolve().parent.parent

async def fetch_from_mcp(query: str, mcp_url: str) -> str:
    """Connects to the tunneled MCP server and searches local files."""
    async with sse_client(mcp_url) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("search_documents", arguments={"keyword": query})
            if result.content and len(result.content) > 0:
                return result.content[0].text
    return ""

@app.route("/", methods=["GET"])
def home():
    return send_file(BASE_DIR / "index.html")

@app.route("/api/chat", methods=["POST"])
def chat():
    try:
        body = request.get_json(silent=True) or {}
        user_message = body.get("message", "").strip()

        if not user_message:
            return jsonify({"error": "Message cannot be empty"}), 400

        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            return jsonify({"error": "GEMINI_API_KEY is not configured in Vercel."}), 500

        mcp_url = os.environ.get("MCP_SERVER_URL", "").strip()
        mcp_context = ""
        source_label = "Mode: General Gemini Chat"

        if mcp_url:
            try:
                mcp_context = asyncio.run(fetch_from_mcp(user_message, mcp_url))
                if mcp_context:
                    source_label = "Source: Connected Local MCP Folder"
            except Exception:
                source_label = "Mode: General Chat (MCP Offline)"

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

        return jsonify({
            "reply": response.text,
            "source": source_label
        })

    except Exception as e:
        return jsonify({"error": str(e)}), 500
