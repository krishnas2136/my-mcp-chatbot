import os
import asyncio
from flask import Flask, request, jsonify, Response
from google import genai
from mcp import ClientSession
from mcp.client.sse import sse_client

app = Flask(__name__)

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Personal AI Assistant (MCP Connected)</title>
  <style>
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif; }
    body { background: #0f172a; color: #f8fafc; display: flex; justify-content: center; align-items: center; height: 100vh; }
    .chat-container { width: 100%; max-width: 720px; height: 90vh; background: #1e293b; border-radius: 14px; display: flex; flex-direction: column; overflow: hidden; box-shadow: 0 10px 30px rgba(0,0,0,0.4); border: 1px solid #334155; }
    .chat-header { background: #0f2942; padding: 16px 20px; display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #334155; }
    .chat-header h1 { font-size: 1.1rem; font-weight: 600; color: #ffffff; }
    .status-badge { font-size: 0.75rem; background: #0284c7; color: #fff; padding: 4px 10px; border-radius: 20px; font-weight: 600; }
    .chat-box { flex: 1; padding: 20px; overflow-y: auto; display: flex; flex-direction: column; gap: 14px; }
    .message { max-width: 80%; padding: 12px 16px; border-radius: 12px; line-height: 1.5; font-size: 0.95rem; white-space: pre-wrap; }
    .user-msg { background: #0284c7; color: #ffffff; align-self: flex-end; border-bottom-right-radius: 2px; }
    .bot-msg { background: #334155; color: #f1f5f9; align-self: flex-start; border-bottom-left-radius: 2px; }
    .source-tag { display: block; font-size: 0.72rem; color: #38bdf8; margin-top: 6px; font-weight: 600; }
    .input-area { display: flex; padding: 14px; background: #0f172a; border-top: 1px solid #334155; gap: 10px; }
    input[type="text"] { flex: 1; padding: 12px 15px; border-radius: 8px; border: 1px solid #475569; background: #1e293b; color: #fff; font-size: 0.95rem; outline: none; }
    input[type="text"]:focus { border-color: #38bdf8; }
    button { background: #0284c7; color: #fff; border: none; padding: 0 20px; border-radius: 8px; font-weight: 600; cursor: pointer; transition: 0.2s; }
    button:hover { background: #0369a1; }
    button:disabled { background: #475569; cursor: not-allowed; }
  </style>
</head>
<body>
  <div class="chat-container">
    <div class="chat-header">
      <h1>My Personal AI Bot</h1>
      <span class="status-badge">Gemini + MCP Ready</span>
    </div>
    <div class="chat-box" id="chatBox">
      <div class="message bot-msg">Hello! Main aapka personal AI assistant hoon. Mujhse koi bhi general baat karein ya apne local MCP folder ki files ke baare mein poochein!</div>
    </div>
    <div class="input-area">
      <input type="text" id="userInput" placeholder="Type your message here..." onkeypress="if(event.key==='Enter') sendMessage()" />
      <button id="sendBtn" onclick="sendMessage()">Send</button>
    </div>
  </div>
  <script>
    const chatBox = document.getElementById("chatBox");
    const userInput = document.getElementById("userInput");
    const sendBtn = document.getElementById("sendBtn");

    function appendMessage(text, sender, sourceInfo = "") {
      const msgDiv = document.createElement("div");
      msgDiv.className = `message ${sender === "user" ? "user-msg" : "bot-msg"}`;
      msgDiv.textContent = text;
      if (sourceInfo) {
        const tag = document.createElement("span");
        tag.className = "source-tag";
        tag.textContent = sourceInfo;
        msgDiv.appendChild(tag);
      }
      chatBox.appendChild(msgDiv);
      chatBox.scrollTop = chatBox.scrollHeight;
    }

    async function sendMessage() {
      const text = userInput.value.trim();
      if (!text) return;
      appendMessage(text, "user");
      userInput.value = "";
      sendBtn.disabled = true;
      sendBtn.textContent = "...";

      try {
        const response = await fetch("/api/chat", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ message: text })
        });
        const data = await response.json();
        if (data.error) {
          appendMessage("Error: " + data.error, "bot");
        } else {
          appendMessage(data.reply, "bot", data.source);
        }
      } catch (err) {
        appendMessage("Network error: Server se connect nahi ho paya.", "bot");
      } finally {
        sendBtn.disabled = false;
        sendBtn.textContent = "Send";
      }
    }
  </script>
</body>
</html>"""

async def fetch_from_mcp(query: str, mcp_url: str) -> str:
    async with sse_client(mcp_url) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("search_documents", arguments={"keyword": query})
            if result.content and len(result.content) > 0:
                return result.content[0].text
    return ""

@app.route("/", methods=["GET"])
def home():
    return Response(HTML_PAGE, mimetype="text/html")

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
