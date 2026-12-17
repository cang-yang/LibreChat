const { nanoid } = require('nanoid');

// A display-only attachment, never a synthetic tool turn in the model history.
function hostedSearchObserver({ publish, artifacts }) {
  const actions = new Set();
  const links = new Map();
  let attachment;

  function cite(a) {
    if ((a?.type !== 'url_citation' && a?.source !== 'url_citation') ||
        typeof a.url !== 'string' || a.url.length > 2048 || links.size >= 40) return;
    let url;
    try {
      url = new URL(a.url);
    } catch {
      return;
    }
    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) return;
    if (!links.has(url.href)) {
      links.set(url.href, {
        link: url.href,
        title: typeof a.title === 'string' && a.title.trim() ? a.title.slice(0, 240) : url.hostname,
        attribution: url.hostname,
        position: links.size + 1,
      });
    }
  }

  return (message, metadata) => {
    if (!metadata?.run_id || metadata.summarization || metadata.hide_sequential_outputs ||
        metadata.executionContext?.parentRunId || !message) return;
    const before = actions.size + links.size;
    const inspect = (item) => {
      if (item?.type === 'web_search_call' && item.status === 'completed' &&
          typeof item.id === 'string' && item.id && actions.size < 128) {
        actions.add(item.id);
      }
      if ((item?.type === 'text' || item?.type === 'output_text') && Array.isArray(item.annotations)) {
        item.annotations.forEach(cite);
      }
    };
    for (const list of [message.additional_kwargs?.tool_outputs, message.response_metadata?.output,
      message.content]) {
      if (!Array.isArray(list)) continue;
      for (const item of list) {
        if (item?.type === 'message' && Array.isArray(item.content)) item.content.forEach(inspect);
        else inspect(item);
      }
    }
    if (before === actions.size + links.size || !actions.size) return;
    if (!attachment) {
      attachment = {
        type: 'web_search',
        toolCallId: `hosted_search_${nanoid()}`,
        messageId: metadata.run_id,
        conversationId: metadata.thread_id,
      };
      artifacts.push(Promise.resolve(attachment));
    }
    // Omit `turn`: the provider already supplies inline links. A numbered turn
    // would shadow a local image or file citation in the same message.
    attachment.web_search = { hostedActions: actions.size, organic: [...links.values()] };
    publish({ ...attachment });
  };
}

module.exports = { hostedSearchObserver };
