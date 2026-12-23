/** Answers Kuma's model requests like OpenAI's chat completions API, from fixed scripts. */

import http from "node:http";

const PORT = Number(process.env.PORT ?? 8080);
const WORD_DELAY_MS = Number(process.env.WORD_DELAY_MS ?? 300);
const MODEL = "kuma-e2e";
// Creates the database <name> with a "Tasks" table, then answers "word1 ... word<n>".
const SCRIPT = /kuma-e2e db=(\S+) words=(\d+)/;
// Next to SCRIPT, asks for sample rows and answers them once a GET of <url> returns.
const ROWS_HOLD = /rows-hold=(\S+)/;
// Also the chat's title, which Kuma asks for without tools.
const UNSCRIPTED_ANSWER = "E2E chat";
const MODEL_CHECK_TOOL = "baserow_model_compatibility_test";
// Asks "Which customer is this about?", then answers "Done for <answer>.".
const ASK_PERSON_SCRIPT = "E2E ask a person";
const ASK_PERSON_TOOL = "ask_person";
const NOBODY_TO_ASK_ANSWER = "Nobody to ask.";
const BUILDERS_RESULT = /"(created|reused)_database"/;
const TABLES_RESULT = /"(created|reused)_tables"/;
const USAGE = { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 };
// What the assistant's navigate tool answers after it showed the object.
const NAVIGATED = "The user's screen now shows it.";

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function textOf(message) {
  if (typeof message.content === "string") return message.content;
  return (message.content ?? []).map((part) => part.text ?? "").join("");
}

/** What a person wrote, also when a shared conversation wraps it with its sender. */
function promptOf(message) {
  const text = textOf(message);
  try {
    const wrapped = JSON.parse(text);
    if (typeof wrapped?.message === "string") return wrapped.message;
  } catch {
    // Plain text, as in a private conversation.
  }
  return text;
}

function toolCall(name, args) {
  return {
    id: `call_${name}`,
    type: "function",
    function: { name, arguments: JSON.stringify(args) },
  };
}

/** The text of a Responses API content value, which is a string or content parts. */
function inputText(content) {
  if (typeof content === "string") return content;
  if (!Array.isArray(content)) return "";
  return content.map((part) => part.text ?? part.refusal ?? "").join("");
}

/** The Responses API input items as the chat messages `nextAnswer` reads. */
function responsesMessages(input) {
  const messages = [];
  for (const item of input ?? []) {
    if (item.type === "function_call_output") {
      messages.push({ role: "tool", content: inputText(item.output) });
    } else if (item.type === "function_call") {
      continue;
    } else if (item.role) {
      const role = item.role === "developer" ? "system" : item.role;
      messages.push({ role, content: inputText(item.content) });
    }
  }
  return messages;
}

/** Wraps a Responses API request body as the chat body `nextAnswer` reads. */
function responsesChatBody(body) {
  return {
    messages: responsesMessages(body.input),
    tools: (body.tools ?? [])
      .filter((tool) => tool.type === "function")
      .map((tool) => ({ function: { name: tool.name } })),
  };
}

/** Says when `ask_person` isn't offered, so a test can tell it was left out. */
function askPersonAnswer(messages, tools) {
  if (!tools.includes(ASK_PERSON_TOOL)) return { text: NOBODY_TO_ASK_ANSWER };
  const result = messages.at(-1);
  if (result?.role === "tool") return { text: `Done for ${textOf(result)}.` };
  return {
    toolCall: toolCall(ASK_PERSON_TOOL, {
      question: "Which customer is this about?",
    }),
  };
}

/** The next answer: `{ toolCall }`, `{ text }`, or `{ words }` streamed one by one. */
function nextAnswer(body) {
  const messages = body.messages ?? [];
  const tools = (body.tools ?? []).map((tool) => tool.function?.name);
  if (tools.includes(MODEL_CHECK_TOOL)) {
    return messages.at(-1)?.role === "tool"
      ? { text: "OK" }
      : { toolCall: toolCall(MODEL_CHECK_TOOL, { value: "e2e" }) };
  }
  const lastUser = messages.findLast((message) => message.role === "user");
  const prompt = lastUser ? promptOf(lastUser) : "";
  if (prompt.includes(ASK_PERSON_SCRIPT)) {
    return askPersonAnswer(messages, tools);
  }
  if (
    prompt === "Create a support database." &&
    tools.includes("create_database")
  ) {
    const result = messages.at(-1);
    if (result?.role === "tool") {
      return {
        text: textOf(result).includes("created_database")
          ? "The support database is ready."
          : "I could not create the support database.",
      };
    }
    return { toolCall: toolCall("create_database", { name: "Support" }) };
  }
  const script = prompt.match(SCRIPT);
  const rowsHold = prompt.match(ROWS_HOLD);
  if (tools.length === 0 || !script) {
    return { text: UNSCRIPTED_ANSWER };
  }
  const [, databaseName, wordCount] = script;
  const results = messages
    .slice(messages.lastIndexOf(lastUser))
    .filter((message) => message.role === "tool")
    .map(textOf);
  const builders = results.find((result) => BUILDERS_RESULT.test(result));
  if (!builders) {
    return { toolCall: toolCall("create_database", { name: databaseName }) };
  }
  const tables = results.find((result) => TABLES_RESULT.test(result));
  if (!tables) {
    return {
      toolCall: toolCall("create_tables", {
        database_id: idAfter(builders, "created_database"),
        tables: [{ name: "Tasks", primary_field_name: "Name", fields: [] }],
      }),
    };
  }
  if (
    tools.includes("navigate") &&
    !results.some((result) => result.includes(NAVIGATED))
  ) {
    return {
      toolCall: toolCall("navigate", {
        type: "database-table",
        database_id: idAfter(builders, "created_database"),
        table_id: idAfter(tables, "created_tables"),
      }),
    };
  }
  return {
    words: Array.from(
      { length: Number(wordCount) },
      (_, index) => `word${index + 1}`
    ),
    ...(rowsHold ? { holdUrl: rowsHold[1] } : {}),
  };
}

/** The first "id" inside the JSON field named `key` of a tool result. */
function idAfter(result, key) {
  const start = result.indexOf(`"${key}"`);
  if (start === -1) return null;
  const match = result.slice(start).match(/"id":\s*(\d+)/);
  return match ? Number(match[1]) : null;
}

/** Waits until the barrier releases the hold at `url`; a failed hold answers at once. */
async function hold(url) {
  try {
    await fetch(url);
  } catch (error) {
    console.error(`kuma model stub: the hold at ${url} failed: ${error}`);
  }
}

function chunk(delta, finishReason = null) {
  return {
    id: "chatcmpl-e2e",
    object: "chat.completion.chunk",
    created: Math.floor(Date.now() / 1000),
    model: MODEL,
    choices: [{ index: 0, delta, finish_reason: finishReason }],
  };
}

async function stream(res, answer) {
  res.writeHead(200, {
    "Content-Type": "text/event-stream",
    "Cache-Control": "no-cache",
  });
  const send = (data) => res.write(`data: ${JSON.stringify(data)}\n\n`);
  if (answer.toolCall) {
    send(
      chunk({
        role: "assistant",
        tool_calls: [{ index: 0, ...answer.toolCall }],
      })
    );
    send(chunk({}, "tool_calls"));
  } else {
    const parts = answer.words ?? [answer.text];
    for (const [index, part] of parts.entries()) {
      if (res.destroyed) return;
      send(
        chunk({ role: "assistant", content: index === 0 ? part : ` ${part}` })
      );
      if (answer.words) await sleep(WORD_DELAY_MS);
    }
    send(chunk({}, "stop"));
  }
  send({ ...chunk({}), choices: [], usage: USAGE });
  res.end("data: [DONE]\n\n");
}

function respond(res, answer) {
  const message = answer.toolCall
    ? { role: "assistant", content: null, tool_calls: [answer.toolCall] }
    : {
        role: "assistant",
        content: answer.words ? answer.words.join(" ") : answer.text,
      };
  res.writeHead(200, { "Content-Type": "application/json" });
  res.end(
    JSON.stringify({
      id: "chatcmpl-e2e",
      object: "chat.completion",
      created: Math.floor(Date.now() / 1000),
      model: MODEL,
      choices: [
        {
          index: 0,
          message,
          finish_reason: answer.toolCall ? "tool_calls" : "stop",
        },
      ],
      usage: USAGE,
    })
  );
}

const RESPONSE_USAGE = {
  input_tokens: USAGE.prompt_tokens,
  input_tokens_details: { cache_write_tokens: 0, cached_tokens: 0 },
  output_tokens: USAGE.completion_tokens,
  output_tokens_details: { reasoning_tokens: 0 },
  total_tokens: USAGE.total_tokens,
};

function responseObject(status, output, usage = null) {
  return {
    id: "resp_e2e",
    object: "response",
    created_at: Math.floor(Date.now() / 1000),
    status,
    model: MODEL,
    output,
    parallel_tool_calls: true,
    tool_choice: "auto",
    tools: [],
    usage,
  };
}

/** Streams an answer as OpenAI Responses API events. */
async function streamResponses(res, answer) {
  res.writeHead(200, {
    "Content-Type": "text/event-stream",
    "Cache-Control": "no-cache",
  });
  let sequence = 0;
  const send = (type, fields) =>
    res.write(
      `event: ${type}\ndata: ${JSON.stringify({
        type,
        sequence_number: sequence++,
        ...fields,
      })}\n\n`
    );
  send("response.created", { response: responseObject("in_progress", []) });
  if (answer.toolCall) {
    const item = {
      id: `fc_${answer.toolCall.id}`,
      type: "function_call",
      call_id: answer.toolCall.id,
      name: answer.toolCall.function.name,
      arguments: "",
      status: "in_progress",
    };
    send("response.output_item.added", { output_index: 0, item });
    send("response.function_call_arguments.delta", {
      item_id: item.id,
      output_index: 0,
      delta: answer.toolCall.function.arguments,
    });
    send("response.function_call_arguments.done", {
      item_id: item.id,
      output_index: 0,
      arguments: answer.toolCall.function.arguments,
    });
    const done = {
      ...item,
      arguments: answer.toolCall.function.arguments,
      status: "completed",
    };
    send("response.output_item.done", { output_index: 0, item: done });
    send("response.completed", {
      response: responseObject("completed", [done], RESPONSE_USAGE),
    });
    res.end();
    return;
  }
  const parts = answer.words ?? [answer.text];
  const text = parts.join(" ");
  const item = {
    id: "msg_e2e",
    type: "message",
    role: "assistant",
    status: "in_progress",
    content: [],
  };
  send("response.output_item.added", { output_index: 0, item });
  send("response.content_part.added", {
    item_id: item.id,
    output_index: 0,
    content_index: 0,
    part: { type: "output_text", text: "", annotations: [] },
  });
  for (const [index, part] of parts.entries()) {
    if (res.destroyed) return;
    send("response.output_text.delta", {
      item_id: item.id,
      output_index: 0,
      content_index: 0,
      delta: index === 0 ? part : ` ${part}`,
      logprobs: [],
    });
    if (answer.words) await sleep(WORD_DELAY_MS);
  }
  send("response.output_text.done", {
    item_id: item.id,
    output_index: 0,
    content_index: 0,
    text,
    logprobs: [],
  });
  send("response.content_part.done", {
    item_id: item.id,
    output_index: 0,
    content_index: 0,
    part: { type: "output_text", text, annotations: [] },
  });
  const done = {
    ...item,
    status: "completed",
    content: [{ type: "output_text", text, annotations: [] }],
  };
  send("response.output_item.done", { output_index: 0, item: done });
  send("response.completed", {
    response: responseObject("completed", [done], RESPONSE_USAGE),
  });
  res.end();
}

function respondResponses(res, answer) {
  let output;
  if (answer.toolCall) {
    output = [
      {
        id: `fc_${answer.toolCall.id}`,
        type: "function_call",
        call_id: answer.toolCall.id,
        name: answer.toolCall.function.name,
        arguments: answer.toolCall.function.arguments,
        status: "completed",
      },
    ];
  } else {
    output = [
      {
        id: "msg_e2e",
        type: "message",
        role: "assistant",
        status: "completed",
        content: [
          {
            type: "output_text",
            text: answer.words ? answer.words.join(" ") : answer.text,
            annotations: [],
          },
        ],
      },
    ];
  }
  res.writeHead(200, { "Content-Type": "application/json" });
  res.end(JSON.stringify(responseObject("completed", output, RESPONSE_USAGE)));
}

const server = http.createServer(async (req, res) => {
  // A run that stops closes its stream early; that must not crash the stub.
  res.on("error", () => {});
  const isResponses = req.url.endsWith("/responses");
  if (
    req.method !== "POST" ||
    (!isResponses && !req.url.endsWith("/chat/completions"))
  ) {
    res.writeHead(404, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ error: { message: `No stub for ${req.url}` } }));
    return;
  }
  let raw = "";
  for await (const piece of req) raw += piece;
  let body;
  try {
    body = JSON.parse(raw);
  } catch {
    res.writeHead(400);
    res.end();
    return;
  }
  const answer = nextAnswer(isResponses ? responsesChatBody(body) : body);
  if (answer.holdUrl) {
    await hold(answer.holdUrl);
  }
  if (isResponses) {
    if (body.stream) {
      await streamResponses(res, answer);
    } else {
      respondResponses(res, answer);
    }
  } else if (body.stream) {
    await stream(res, answer);
  } else {
    respond(res, answer);
  }
});

server.listen(PORT, () => {
  console.log(`kuma model stub listening on ${PORT}`);
});
