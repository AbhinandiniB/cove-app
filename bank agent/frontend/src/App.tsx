import {useEffect, useRef, useState} from "react"
import {ArrowUp, ArrowUpRight, ChevronDown, BookOpen, ChartNoAxesColumnIncreasing, Globe2, Menu, MessageSquare, Plus, ReceiptText, ShieldCheck, Sparkles, X, Wifi, CircleHelp} from "lucide-react"
import {ask, type Reply, type Trace} from "./api"
import "./trace.css"
import "@fontsource-variable/manrope"
import "@fontsource-variable/lora"
import "@fontsource-variable/lora/wght-italic.css"

const customers = ["Priya Kapoor","Ishaan Chatterjee","Rajesh Kapoor","Priya Verma","Ananya Chatterjee","Pari Malhotra","Saanvi Malhotra","Sai Rao","Anika Rao","Diya Menon"]
const prompts = [
  [ReceiptText,"Annual fee","Was my annual fee waived?"],
  [ChartNoAxesColumnIncreasing,"Credit limit","Can I increase my credit limit?"],
  [Globe2,"Overseas spending","What is the foreign currency markup?"],
  [ShieldCheck,"Dispute a charge","Someone used my card at a shop I have never been to."]
] as const
const statuses = {answer:"Answered", refuse:"Unable to verify", refer:"Review needed", error:"Unable to complete", decline_with_reason:"Declined", raise_request:"Request created"}
type Turn = {question:string; reply?:Reply; failure?:string}
type Chat = {id:number; turns:Turn[]}

function TracePanel({trace:t}:{trace:Trace}) {
  const errors = t.error || t.steps.some(s=>s.error) || t.models.some(m=>m.error_type)
  return <details className="trace">
    <summary><ChartNoAxesColumnIncreasing size={15}/> View trace · {Math.round(t.latency_ms)} ms <ChevronDown size={15}/></summary>
    <div className="metrics">
      <div><b>Backend latency</b> {t.latency_ms} ms · HTTP {t.http_status}</div>
      <div><b>Reported tokens</b> {t.tokens} · {t.models.length ? "Hosted model" : "No recorded model calls"}</div>
      {t.error && <div className="issue">{t.error}</div>}
      {t.models.map((m,i)=><div key={i} className="attempt">
        <b>{i && t.fallback_used ? "Fallback" : "Model"}</b> {m.actual_model || m.requested_model} · {m.latency_ms} ms
        <div>Input {m.prompt_tokens ?? "—"} · Output {m.completion_tokens ?? "—"} tokens</div>
        {m.error_type && <span className="issue">{m.error_type}</span>}
      </div>)}
      {t.steps.map((s,i)=>{
        const previous=t.steps.slice(0,i).filter(p=>p.name===s.name).length
        return <div className="stage" key={i}>
          <span>{s.name.replaceAll("_"," ")}{previous>0 && " · retry "+previous}
            {s.sections!==undefined && " · "+s.sections+" sections"}
            {s.error && <span className="issue"> · {s.error}</span>}</span>
          <span>{s.ms} ms</span>
        </div>
      })}
      {!errors && <div>No errors recorded</div>}
      <div className="trace-note">Step timings can overlap. Only reported model tokens are counted.</div>
      <div className="trace-note">Trace ID <span>{t.trace_id}</span></div>
    </div>
  </details>
}

function Answer({reply:r}:{reply:Reply}) {
  return <div className="answer">
    <strong><Sparkles size={17}/> Cove <small>{statuses[r.status]}</small></strong>
    <p>{r.message}</p>
    {r.queue && <div className="queue">{r.request_id ? "Assigned to" : "Suggested team"} · {r.queue}</div>}
    <div className="inspect">
    {r.claims.length > 0 && <details><summary><BookOpen size={15}/> View sources ({r.citations.length}) <ChevronDown size={15}/></summary>
      {r.claims.map((claim,i)=><div className="claim" key={i}>{claim.text}<br/>
        {claim.sources.map(s=><code key={s}>{s==="account_state"?"Account record":s==="service_request"?"Request receipt":s}</code>)}
      </div>)}</details>}
    {r.trace && <TracePanel trace={r.trace}/>}
    </div>
  </div>
}

export default function App(){
  const [customer,setCustomer]=useState(0)
  const [chats,setChats]=useState<Chat[]>([])
  const [active,setActive]=useState<number|null>(null)
  const [draft,setDraft]=useState("")
  const [busy,setBusy]=useState(false)
  const [online,setOnline]=useState<boolean|null>(null)
  const [menu,setMenu]=useState(false)
  const modal=useRef<HTMLDialogElement>(null)
  const input=useRef<HTMLTextAreaElement>(null)
  const bottom=useRef<HTMLDivElement>(null)
  const turns=chats.find(c=>c.id===active)?.turns
  const name=customers[customer]
  const id="CUST-200"+customer
  useEffect(()=>{
    let live=true
    const ping=async()=>{
      try {
        const res=await fetch("/ready",{signal:AbortSignal.timeout(5000)})
        const ok=res.ok && (await res.json()).status==="ready"
        if(live) setOnline(ok)
      }catch{if(live)setOnline(false)}
    }
    void ping()
    const timer=setInterval(ping,15000)
    return ()=>{live=false; clearInterval(timer)}
  },[])
  useEffect(()=>{if(turns) bottom.current?.scrollIntoView({block:"end"})},[turns])
  function changeChat(next:number|null){
    setActive(next);setDraft("");setMenu(false)
  }
  async function send(write=false){
    const question=draft.trim()
    if(busy||!question)return
    modal.current?.close()
    const key=active??Date.now()
    const before=turns??[]
    function update(turn:Turn){
      setChats(prev=>[{id:key,turns:[...before,turn]},...prev.filter(c=>c.id!==key)])
    }
    setActive(key);setBusy(true);setDraft("");update({question})
    try{
      const reply=await ask(id,question,write)
      update({question,reply})
    }catch{
      update({question,failure:write?"Request status unknown. Check with support before submitting again.":"Couldn’t reach the assistant. Check that the backend is running."})
    }finally{setBusy(false)}
  }
  function review(){
    if(!draft.trim()||busy)return
    if(/\b(dispute|complaint|used my card|unauthori[sz]ed)\b/i.test(draft)) modal.current?.showModal()
    else void send()
  }
  return <div className="shell">
    {menu&&<button className="shade" aria-label="Close navigation" onClick={()=>setMenu(false)}/>}
    <aside className={menu?"open":""}>
      <div className="brand"><span className="logo"><i/><i/><i/></span>Cove<button aria-label="Close menu" className="mobile" onClick={()=>setMenu(false)}><X/></button></div>
      <button className="new" disabled={busy} onClick={()=>changeChat(null)}><Plus size={19}/>New chat</button>
      <div className="caption">Recent chats</div>
      <nav>{!chats.length&&<p>Your chats will appear here.</p>}
        {chats.map(c=><button disabled={busy} className={active===c.id?"selected":""} key={c.id} onClick={()=>changeChat(c.id)}><MessageSquare size={16}/><span>{c.turns[0].question}</span></button>)}
      </nav>
      <div className="caption">Selected card</div>
      <div className="card">
        <svg viewBox="0 0 240 140" preserveAspectRatio="none" aria-hidden="true">{Array.from({length:36},(_,i)=><path key={i} d={'M -20 '+(68+i*3)+' C 90 '+(180-i*3)+' 140 '+(-65+i*6)+' 270 '+(30+i*2)} />)}</svg>
        <div>Cove <Wifi size={20}/></div>
        <footer>{name}<small>{customer===2||customer===3||customer===4?"Classic":"Signature"}</small></footer>
      </div>
      <label className="profile"><b>{name.split(" ").map(n=>n[0])}</b><span>{name}<small>{id} · Demo</small></span><ChevronDown size={17}/>
        <select aria-label="Demo customer" disabled={busy} value={customer} onChange={e=>{setCustomer(Number(e.target.value));setChats([]);changeChat(null)}}>
          {customers.map((n,i)=><option key={i} value={i}>{n} · CUST-200{i}</option>)}
        </select>
      </label>
    </aside>
    <main>
      <header><button aria-label="Open menu" className="mobile" onClick={()=>setMenu(true)}><Menu/></button>Card assistant
        <div className={online?"status on":"status"}>{online===null?"Connecting":online?"Online":"Offline"}</div>
      </header>
      <section aria-live="polite">
        {!turns?<div className="welcome">
          <div className="spark"><Sparkles size={31} strokeWidth={1.7}/></div>
          <h1>How can I help, <em>{name.split(" ")[0]}?</em></h1>
          <p>Ask about your card or start with a common question.</p>
          <div className="grid">{prompts.map(([Icon,title,q])=><button key={title} onClick={()=>{setDraft(q);input.current?.focus()}}>
            <span><Icon size={21}/>{title}<ArrowUpRight size={17}/></span>{q}</button>)}</div>
        </div>:<div className="history">{turns.map((t,i)=><article key={i}>
          <div className="bubble">{t.question}</div>
          {t.reply?<Answer reply={t.reply}/>:<p role="status">{t.failure||"Checking your question…"}</p>}
        </article>)}<div ref={bottom}/></div>}
      </section>
      <div className="bottom">
        <form onSubmit={e=>{e.preventDefault();review()}}>
          <textarea ref={input} disabled={busy} rows={2} maxLength={1500} aria-label="Your question" placeholder="Ask about your card…" value={draft} onChange={e=>setDraft(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();review()}}}/>
          <button aria-label="Send question" disabled={busy||!draft.trim()}><ArrowUp/></button>
        </form>
        <small><ShieldCheck size={14}/> Demo accounts only. Never share PINs, passwords or card numbers.</small>
      </div>
    </main>
    <dialog ref={modal}><CircleHelp/><h2>How should Cove handle this?</h2><p>{draft}</p>
      <p>Creating a request may save this message for {name} in the local demo database.</p>
      <button className="new" onClick={()=>void send(true)}>Create service request</button>
      <button onClick={()=>void send()}>Ask without creating a request</button>
      <button onClick={()=>modal.current?.close()}>Cancel</button>
    </dialog>
  </div>
}
