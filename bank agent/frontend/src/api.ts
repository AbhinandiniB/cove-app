export type Trace = {
  trace_id: string
  latency_ms: number
  http_status: number
  tokens: number
  fallback_used: boolean
  error?: string
  steps: {name:string; ms:number; sections?:number; error?:string}[]
  models: {
    requested_model:string; actual_model:string|null; latency_ms:number
    prompt_tokens:number|null; completion_tokens:number|null; error_type:string|null
  }[]
}

export type Reply = {
  trace?: Trace
  status: "answer" | "refuse" | "refer" | "error" | "decline_with_reason" | "raise_request"
  message: string
  claims: { text: string; sources: string[] }[]
  citations: string[]
  request_id: string | null
  queue: string | null
}

export async function ask(customer_id: string, question: string, create_request: boolean): Promise<Reply> {
  const response = await fetch("/api/v1/chat", {
    method: "POST", headers: {"Content-Type": "application/json", "X-Include-Trace": "1"},
    body: JSON.stringify({customer_id, question, create_request}),
    signal: AbortSignal.timeout(30000)
  })
  const raw = response.headers.get("X-Agent-Trace")
  const trace: Trace | undefined = raw ? JSON.parse(raw) : undefined
  if (!response.ok) {
    if (!trace) throw new Error(String(response.status))
    return {status:"error", trace, claims:[], citations:[], request_id:null, queue:null,
      message:create_request ? "Request status unknown. Check with support before submitting again."
        : "The assistant could not complete this request."}
  }
  return {...await response.json(), trace}
}
