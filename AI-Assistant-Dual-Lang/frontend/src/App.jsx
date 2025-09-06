import React, { useState, useEffect } from "react";

export default function App() {
  const [token, setToken] = useState(localStorage.getItem("token"));
  const [authMode, setAuthMode] = useState("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  const [sessions, setSessions] = useState([]);
  const [sessionId, setSessionId] = useState("default-session");
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [lang, setLang] = useState("auto");

  // fetch sessions
  useEffect(() => {
    if (!token) return;
    fetch("http://localhost:8081/sessions", {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(r => r.json())
      .then(data => setSessions(data.sessions || []))
      .catch(()=>{});
  }, [token]);

  // load history for session
  useEffect(() => {
    if (!token) return;
    fetch(`http://localhost:8081/history/${sessionId}`, {
      headers: { Authorization: `Bearer ${token}` },
    })
      .then(r => r.json())
      .then(data => setMessages(data.history || []))
      .catch(()=>{});
  }, [sessionId, token]);

  const handleAuth = async () => {
    if (authMode === "signup") {
      await fetch("http://localhost:8081/signup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      setAuthMode("login");
      return;
    }
    const form = new URLSearchParams();
    form.append("username", username);
    form.append("password", password);
    const res = await fetch("http://localhost:8081/login", {
      method: "POST",
      body: form,
    });
    const data = await res.json();
    if (data.access_token) {
      localStorage.setItem("token", data.access_token);
      setToken(data.access_token);
    } else {
      alert("Login failed");
    }
  };

  const handleNewSession = () => {
    const newId = `session-${Date.now()}`;
    setSessionId(newId);
    setMessages([]);
    if (!sessions.includes(newId)) setSessions([...sessions, newId]);
  };

  const handleSend = async () => {
    if (!input.trim() || !token) return;
    const newMessages = [...messages, { role: "user", content: input }];
    setMessages(newMessages);
    setInput("");
    setLoading(true);

    const res = await fetch(
      `http://localhost:8081/ask/${sessionId}?stream=true&lang=${lang}`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${token}`,
        },
        body: JSON.stringify({ query: input }),
      }
    );

    const reader = res.body.getReader();
    let reply = "";
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      reply += new TextDecoder().decode(value);
      setMessages([...newMessages, { role: "assistant", content: reply }]);
    }

    setLoading(false);
    const sres = await fetch("http://localhost:8081/sessions", {
      headers: { Authorization: `Bearer ${token}` },
    });
    const sdata = await sres.json();
    setSessions(sdata.sessions || []);
  };

  if (!token) {
    return (
      <div style={{padding:20}}>
        <h2>Login / Signup</h2>
        <input placeholder="username" value={username} onChange={e=>setUsername(e.target.value)} /><br/>
        <input placeholder="password" type="password" value={password} onChange={e=>setPassword(e.target.value)} /><br/>
        <button onClick={handleAuth}>{authMode==="login"?"Login":"Signup"}</button>
        <p onClick={()=>setAuthMode(authMode==="login"?"signup":"login")} style={{color:"blue",cursor:"pointer"}}>
          {authMode==="login" ? "Create account" : "Have account? Login"}
        </p>
      </div>
    );
  }

  return (
    <div style={{display:"flex", flexDirection:"column", height:"100vh"}}>
      <div style={{background:"#1167b1", color:"white", padding:10, display:"flex", justifyContent:"space-between", alignItems:"center"}}>
        <h3>हिंदी/English AI Chat</h3>
        <div>
          <select value={sessionId} onChange={e=>setSessionId(e.target.value)}>
            {sessions.map(s=> <option key={s} value={s}>{s}</option>)}
          </select>
          <button onClick={handleNewSession}>New Chat</button>
          <select value={lang} onChange={e=>setLang(e.target.value)}>
            <option value="auto">Auto</option>
            <option value="hindi">Hindi</option>
            <option value="english">English</option>
          </select>
          <button onClick={()=>{ localStorage.removeItem("token"); setToken(null); }}>Logout</button>
        </div>
      </div>

      <div style={{flex:1, padding:10, overflowY:"auto"}}>
        {messages.map((m,i)=>(
          <div key={i} style={{margin:5, alignSelf: m.role==="user"?"flex-end":"flex-start", background: m.role==="user"?"#bde0fe":"#d1f7c4", padding:8, borderRadius:8, maxWidth:"70%"}}>
            {m.content}
          </div>
        ))}
        {loading && <div>सोच रहा हूँ...</div>}
      </div>

      <div style={{padding:10, display:"flex"}}>
        <input style={{flex:1}} value={input} onChange={e=>setInput(e.target.value)} placeholder="Type message..." />
        <button onClick={handleSend}>Send</button>
      </div>
    </div>
  );
}
