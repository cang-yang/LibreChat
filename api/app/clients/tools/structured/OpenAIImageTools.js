const axios = require('axios');
const { v4 } = require('uuid');
const OpenAI = require('openai');
const FormData = require('form-data');
const { logger } = require('@librechat/data-schemas');
const { tool } = require('@librechat/agents/langchain/tools');
const { ContentTypes, EImageOutputType, FileContext } = require('librechat-data-provider');
const {
  formatToolError,
  oaiToolkit,
  isCodexImageRoute,
  imageReferenceLabel,
  extractBaseURL,
  getProxyDispatcher,
  applyAxiosProxyConfig,
} = require('@librechat/api');
const { getStrategyFunctions } = require('~/server/services/Files/strategies');
const { getFiles } = require('~/models');

// Tool instances can be reconstructed between calls. Never share outputs or retry state across requests/agents.
const imageTurns = new WeakMap();
const moderationBlockedMessage =
  '[moderation_blocked] The image request was blocked by the provider. Do not repeat this request.';

const imageFailureMessages = {
  unsupported_background:
    'The configured image provider cannot generate transparent backgrounds. Do not substitute an opaque image without asking.',
  unsupported_count: 'The configured image provider supports one image per request.',
  reference_unavailable:
    'One or more reference images are unavailable. Ask the user to attach or identify the image again; do not substitute text-only generation.',
  reference_read_failed: 'The reference image could not be read. No edit was sent.',
  invalid_request: 'The image provider rejected this request or its parameters.',
  rate_limited: 'The image provider is temporarily rate limited.',
  provider_unavailable:
    'The image provider could not finish the request. No image was delivered; do not retry on your own.',
  invalid_image: 'The image provider did not return a usable image.',
  moderation_blocked: moderationBlockedMessage,
  attachment_save_failed: 'An image was returned but could not be saved to the chat.',
  cancelled: 'The image request was cancelled.',
};

function reportImageFailure(operation, reason, error, req) {
  const status = error?.status ?? error?.response?.status;
  const code = error?.code ?? error?.error?.code ?? error?.response?.data?.error?.code;
  const requestId =
    error?.request_id ??
    error?.headers?.get?.('x-request-id') ??
    error?.response?.headers?.['x-request-id'];
  logger.warn('[ImageGenOAI] Image request did not deliver an attachment', {
    operation,
    reason,
    status: Number.isInteger(status) ? status : undefined,
    providerCode: typeof code === 'string' && /^[a-z0-9_-]{1,80}$/i.test(code) ? code : undefined,
    providerRequestId:
      typeof requestId === 'string' && /^[a-z0-9_-]{1,100}$/i.test(requestId)
        ? requestId
        : undefined,
    requestId: req?.id,
  });
  return [`Error processing tool: ${imageFailureMessages[reason]}`, {}];
}

function providerFailure(operation, error, signal, req) {
  const status = error?.status ?? error?.response?.status;
  const code = error?.error?.code ?? error?.response?.data?.error?.code ?? error?.code;
  let reason = 'provider_unavailable';
  if (signal?.aborted) {
    reason = 'cancelled';
  } else if (status === 400 && code === 'moderation_blocked') {
    reason = 'moderation_blocked';
  } else if (code === 'image_generation_failed') {
    reason = 'invalid_image';
  } else if (status === 429) {
    reason = 'rate_limited';
  } else if (Number.isInteger(status) && status >= 400 && status < 500 && status !== 408) {
    reason = 'invalid_request';
  }
  return reportImageFailure(operation, reason, error, req);
}

const displayMessage =
  "The tool displayed an image. All generated images are already plainly visible, so don't repeat the descriptions in detail. Do not list download links as they are available in the UI already. The user may download the images by clicking on them, but do not mention anything about downloading to the user.";

/**
 * Replaces unwanted characters from the input string
 * @param {string} inputString - The input string to process
 * @returns {string} - The processed string
 */
function replaceUnwantedChars(inputString) {
  return inputString
    .replace(/\r\n|\r|\n/g, ' ')
    .replace(/"/g, '')
    .trim();
}

function returnValue(value) {
  if (typeof value === 'string') {
    return [value, {}];
  } else if (typeof value === 'object') {
    if (Array.isArray(value)) {
      return value;
    }
    return [displayMessage, value];
  }
  return value;
}

function createAbortHandler() {
  return function () {
    logger.debug('[ImageGenOAI] Image generation aborted');
  };
}

/**
 * Creates OpenAI Image tools (generation and editing)
 * @param {Object} fields - Configuration fields
 * @param {ServerRequest} fields.req - Whether the tool is being used in an agent context
 * @param {boolean} fields.isAgent - Whether the tool is being used in an agent context
 * @param {string} fields.IMAGE_GEN_OAI_API_KEY - The OpenAI API key
 * @param {boolean} [fields.override] - Whether to override the API key check, necessary for app initialization
 * @param {MongoFile[]} [fields.imageFiles] - The images to be used for editing
 * @param {string} [fields.imageOutputType] - The image output type configuration
 * @param {string} [fields.fileStrategy] - The file storage strategy
 * @param {typeof import('~/server/services/Files/process').saveBase64Image} [fields.saveBase64Image]
 * @returns {Array<ReturnType<tool>>} - Array of image tools
 */
function createOpenAIImageTools(fields = {}) {
  /** @type {boolean} Used to initialize the Tool without necessary variables. */
  const override = fields.override ?? false;
  /** @type {boolean} */
  if (!override && !fields.isAgent) {
    throw new Error('This tool is only available for agents.');
  }
  const { req, saveBase64Image } = fields;
  const imageOutputType = fields.imageOutputType || EImageOutputType.PNG;
  const appFileStrategy = fields.fileStrategy;

  const getApiKey = () => {
    const apiKey = process.env.IMAGE_GEN_OAI_API_KEY ?? '';
    if (!apiKey && !override) {
      throw new Error('Missing IMAGE_GEN_OAI_API_KEY environment variable.');
    }
    return apiKey;
  };

  let apiKey = fields.IMAGE_GEN_OAI_API_KEY ?? getApiKey();
  const closureConfig = { apiKey };

  const imageModel = process.env.IMAGE_GEN_OAI_MODEL || 'gpt-image-2.5-flare';

  let baseURL = 'https://api.openai.com/v1/';
  if (!override && process.env.IMAGE_GEN_OAI_BASEURL) {
    baseURL = extractBaseURL(process.env.IMAGE_GEN_OAI_BASEURL);
    closureConfig.baseURL = baseURL;
  }

  // Note: Azure may not yet support the latest image generation models
  if (
    !override &&
    process.env.IMAGE_GEN_OAI_AZURE_API_VERSION &&
    process.env.IMAGE_GEN_OAI_BASEURL
  ) {
    baseURL = process.env.IMAGE_GEN_OAI_BASEURL;
    closureConfig.baseURL = baseURL;
    closureConfig.defaultQuery = { 'api-version': process.env.IMAGE_GEN_OAI_AZURE_API_VERSION };
    closureConfig.defaultHeaders = {
      'api-key': process.env.IMAGE_GEN_OAI_API_KEY,
      'Content-Type': 'application/json',
    };
    closureConfig.apiKey = process.env.IMAGE_GEN_OAI_API_KEY;
  }

  const imageFiles = fields.imageFiles ?? [];
  const isCodex = !override && isCodexImageRoute();
  const generationDefinition = oaiToolkit.image_gen_oai;
  let turn;
  if (isCodex && req) {
    const actors = imageTurns.get(req) ?? new Map();
    imageTurns.set(req, actors);
    const actor = fields.agentId ?? '';
    turn = actors.get(actor) ?? {
      outputs: new Map(),
      uncertain: false,
      blocked: false,
      invalidCalls: 0,
    };
    actors.set(actor, turn);
  }
  const stopAfterFailure = () => [
    turn.blocked
      ? `Error processing tool: ${moderationBlockedMessage}`
      : 'Error processing tool: A previous image request in this turn may have reached the provider. Do not submit another; tell the user and wait for confirmation in a new message.',
    {},
  ];
  function upstreamFailure(operation, error, signal) {
    const status = error?.status ?? error?.response?.status;
    const code = error?.error?.code ?? error?.response?.data?.error?.code ?? error?.code;
    if (turn && status === 400 && code === 'moderation_blocked') {
      turn.blocked = true;
    }
    if (turn && (!Number.isInteger(status) || status >= 500 || status === 408 || signal?.aborted)) {
      turn.uncertain = true;
    }
    return providerFailure(operation, error, signal, req);
  }

  async function attachCodexImage(operation, base64Image, mimeType, signal) {
    if (signal?.aborted) {
      return reportImageFailure(operation, 'cancelled', null, req);
    }
    if (typeof base64Image !== 'string' || !base64Image.trim()) {
      if (turn) turn.uncertain = true;
      return reportImageFailure(operation, 'invalid_image', null, req);
    }
    const fileId = v4();
    const url = `data:image/${mimeType};base64,${base64Image}`;
    let file;
    try {
      file = await saveBase64Image(url, {
        req,
        file_id: fileId,
        filename: 'generated-image',
        endpoint: process.env.LC_CODEX_IMAGE_CHAT_ENDPOINT,
        context: FileContext.image_generation,
      });
      if (!file?.file_id || !file?.filepath) {
        throw new Error('Missing saved image record');
      }
    } catch (error) {
      if (turn) turn.uncertain = true;
      return reportImageFailure(operation, 'attachment_save_failed', error, req);
    }
    if (signal?.aborted) {
      return reportImageFailure(operation, 'cancelled', null, req);
    }
    turn?.outputs.set(file.file_id, file);
    return [
      [
        {
          type: ContentTypes.TEXT,
          text:
            'The image is attached. Respond briefly in the user language without adding links or calling the tool again.' +
            `\\n\\ngenerated_image_id: "${file.file_id}"`,
        },
      ],
      { persistedCodexImage: file },
    ];
  }

  /**
   * Image Generation Tool
   */
  const imageGenTool = tool(
    async (
      {
        prompt,
        background = 'auto',
        n = 1,
        output_compression = 100,
        quality = 'auto',
        size = 'auto',
      },
      runnableConfig,
    ) => {
      if (!prompt) {
        throw new Error('Missing required field: prompt');
      }
      if (turn?.blocked || turn?.uncertain) return stopAfterFailure();
      if (isCodex && background === 'transparent') {
        return reportImageFailure('generate', 'unsupported_background', null, req);
      }
      if (isCodex && n !== 1) {
        return reportImageFailure('generate', 'unsupported_count', null, req);
      }
      const clientConfig = { ...closureConfig };
      const proxyDispatcher = getProxyDispatcher();
      if (proxyDispatcher) {
        clientConfig.fetchOptions = {
          dispatcher: proxyDispatcher,
        };
      }

      /** @type {OpenAI} */
      const openai = new OpenAI(clientConfig);
      let output_format = imageOutputType;
      if (
        background === 'transparent' &&
        output_format !== EImageOutputType.PNG &&
        output_format !== EImageOutputType.WEBP
      ) {
        logger.warn(
          '[ImageGenOAI] Transparent background requires PNG or WebP format, defaulting to PNG',
        );
        output_format = EImageOutputType.PNG;
      }

      let resp;
      /** @type {AbortSignal} */
      let derivedSignal = null;
      /** @type {() => void} */
      let abortHandler = null;

      try {
        if (runnableConfig?.signal) {
          derivedSignal = AbortSignal.any([runnableConfig.signal]);
          abortHandler = createAbortHandler();
          derivedSignal.addEventListener('abort', abortHandler, { once: true });
        }

        // Codex Proxy's account-mode image endpoint accepts one image per request.
        const viaCodex = isCodex;
        resp = await openai.images.generate(
          viaCodex
            ? {
                model: imageModel,
                prompt: prompt.trim(),
                n: 1,
                size: size === 'auto' ? '1024x1024' : size,
                quality: quality === 'high' ? 'hd' : 'standard',
                background,
                output_format: 'png',
                response_format: 'b64_json',
              }
            : {
                model: imageModel,
                prompt: replaceUnwantedChars(prompt),
                n: Math.min(Math.max(1, n), 10),
                background,
                output_format,
                output_compression:
                  output_format === EImageOutputType.WEBP || output_format === EImageOutputType.JPEG
                    ? output_compression
                    : undefined,
                quality,
                size,
              },
          {
            signal: derivedSignal,
            ...(viaCodex ? { maxRetries: 0, timeout: 180_000 } : {}),
          },
        );
      } catch (error) {
        if (isCodex) {
          return upstreamFailure('generate', error, runnableConfig?.signal);
        }
        return returnValue(formatToolError(error, 'OpenAI image generation'));
      } finally {
        if (abortHandler && derivedSignal) {
          derivedSignal.removeEventListener('abort', abortHandler);
        }
      }

      if (isCodex) {
        return attachCodexImage(
          'generate',
          resp?.data?.[0]?.b64_json,
          EImageOutputType.PNG,
          runnableConfig?.signal,
        );
      }
      if (!resp) {
        return returnValue(
          'Something went wrong when trying to generate the image. The OpenAI API may be unavailable',
        );
      }

      // For gpt-image-1, the response contains base64-encoded images
      // TODO: handle cost in `resp.usage`
      const base64Image = resp.data?.[0]?.b64_json;

      if (!base64Image) {
        return returnValue(
          'No image data returned from OpenAI API. There may be a problem with the API or your configuration.',
        );
      }

      const content = [
        {
          type: ContentTypes.IMAGE_URL,
          image_url: {
            url: `data:image/${output_format};base64,${base64Image}`,
          },
        },
      ];

      const file_ids = [v4()];
      const response = [
        {
          type: ContentTypes.TEXT,
          text:
            (baseURL === process.env.LC_CODEX_IMAGE_BASE_URL
              ? "Image generation succeeded and the image is attached in this chat. Now send a short, non-empty confirmation in the user's language, without repeating the prompt, adding a link, or calling the tool again."
              : displayMessage) + `\n\ngenerated_image_id: "${file_ids[0]}"`,
        },
      ];
      return [response, { content, file_ids }];
    },
    generationDefinition,
  );

  /**
   * Image Editing Tool
   */
  const imageEditTool = tool(
    async ({ prompt, image_ids, quality = 'auto', size = 'auto' }, runnableConfig) => {
      if (!prompt) {
        throw new Error('Missing required field: prompt');
      }
      if (turn?.blocked || turn?.uncertain) return stopAfterFailure();

      const clientConfig = { ...closureConfig };
      const proxyDispatcher = getProxyDispatcher();
      if (proxyDispatcher) {
        clientConfig.fetchOptions = {
          dispatcher: proxyDispatcher,
        };
      }

      const formData = new FormData();
      formData.append('model', imageModel);
      formData.append('prompt', replaceUnwantedChars(prompt));
      // TODO: `mask` support
      // TODO: more than 1 image support
      // formData.append('n', n.toString());
      formData.append('quality', quality);
      formData.append('size', size);
      if (isCodex) {
        formData.append('output_format', 'png');
      }

      /** @type {Record<FileSources, undefined | NodeStreamDownloader<File>>} */
      const streamMethods = {};

      const requestFilesMap = new Map(imageFiles.map((f) => [f.file_id, f]));
      for (const [id, file] of turn?.outputs ?? []) requestFilesMap.set(id, file);
      const labels = new Map();
      if (isCodex) {
        for (const file of requestFilesMap.values()) {
          const label = imageReferenceLabel(file.file_id);
          labels.set(label, labels.has(label) ? null : file);
        }
      }

      const orderedFiles = new Array(image_ids.length);
      const idsToFetch = [];
      const indexOfMissing = Object.create(null);

      for (let i = 0; i < image_ids.length; i++) {
        const id = image_ids[i];
        const file = requestFilesMap.get(id) ?? labels.get(id);

        if (file) {
          orderedFiles[i] = file;
        } else {
          idsToFetch.push(id);
          indexOfMissing[id] = i;
        }
      }

      if (isCodex && idsToFetch.length && requestFilesMap.size > 0) {
        if (turn) turn.invalidCalls++;
        const choices = [...requestFilesMap.keys()].join(', ');
        return [
          `Error processing tool: No edit was sent. Unknown image reference. Available file IDs: ${choices}. ${
            turn?.invalidCalls > 1
              ? 'Stop and ask which listed image is intended; do not retry.'
              : 'Correct the selection once using the listed IDs, or ask which listed image is intended. No reupload is needed.'
          }`,
          {},
        ];
      }
      if (!isCodex && idsToFetch.length) {
        const fetchedFiles = await getFiles(
          {
            user: req.user.id,
            file_id: { $in: idsToFetch },
            height: { $exists: true },
            width: { $exists: true },
          },
          {},
          {},
        );

        for (const file of fetchedFiles) {
          requestFilesMap.set(file.file_id, file);
          orderedFiles[indexOfMissing[file.file_id]] = file;
        }
      }
      if (
        isCodex &&
        (orderedFiles.length === 0 || Array.from(orderedFiles).some((file) => !file))
      ) {
        if (turn) turn.invalidCalls++;
        return reportImageFailure('edit', 'reference_unavailable', null, req);
      }
      for (const imageFile of orderedFiles) {
        if (!imageFile) {
          continue;
        }
        /** @type {NodeStream<File>} */
        let stream;
        /** @type {NodeStreamDownloader<File>} */
        let getDownloadStream;
        const source = imageFile.source || appFileStrategy;
        if (!source) {
          throw new Error('No source found for image file');
        }
        if (streamMethods[source]) {
          getDownloadStream = streamMethods[source];
        } else {
          ({ getDownloadStream } = getStrategyFunctions(source));
          streamMethods[source] = getDownloadStream;
        }
        if (!getDownloadStream) {
          throw new Error(`No download stream method found for source: ${source}`);
        }
        try {
          stream = await getDownloadStream(req, imageFile.filepath);
        } catch (error) {
          if (isCodex) {
            return reportImageFailure('edit', 'reference_read_failed', error, req);
          }
          throw error;
        }
        if (!stream) {
          if (isCodex) {
            return reportImageFailure('edit', 'reference_read_failed', null, req);
          }
          throw new Error('Failed to get download stream for image file');
        }
        formData.append('image[]', stream, {
          filename: imageFile.filename,
          contentType: imageFile.type,
        });
      }

      /** @type {import('axios').RawAxiosHeaders} */
      let headers = {
        ...formData.getHeaders(),
      };

      if (process.env.IMAGE_GEN_OAI_AZURE_API_VERSION && process.env.IMAGE_GEN_OAI_BASEURL) {
        headers['api-key'] = apiKey;
      } else {
        headers['Authorization'] = `Bearer ${apiKey}`;
      }

      /** @type {AbortSignal} */
      let derivedSignal = null;
      /** @type {() => void} */
      let abortHandler = null;

      try {
        if (runnableConfig?.signal) {
          derivedSignal = AbortSignal.any([runnableConfig.signal]);
          abortHandler = createAbortHandler();
          derivedSignal.addEventListener('abort', abortHandler, { once: true });
        }

        /** @type {import('axios').AxiosRequestConfig} */
        const axiosConfig = {
          headers,
          ...clientConfig,
          signal: derivedSignal,
          baseURL,
          ...(isCodex ? { timeout: 180_000 } : {}),
        };

        applyAxiosProxyConfig(axiosConfig, baseURL);

        if (process.env.IMAGE_GEN_OAI_AZURE_API_VERSION && process.env.IMAGE_GEN_OAI_BASEURL) {
          axiosConfig.params = {
            'api-version': process.env.IMAGE_GEN_OAI_AZURE_API_VERSION,
            ...axiosConfig.params,
          };
        }
        const response = await axios.post('/images/edits', formData, axiosConfig);
        if (isCodex) {
          return attachCodexImage(
            'edit',
            response?.data?.data?.[0]?.b64_json,
            EImageOutputType.PNG,
            runnableConfig?.signal,
          );
        }

        if (!response.data || !response.data.data || !response.data.data.length) {
          return returnValue(
            'No image data returned from OpenAI API. There may be a problem with the API or your configuration.',
          );
        }

        const base64Image = response.data.data[0].b64_json;
        if (!base64Image) {
          return returnValue(
            'No image data returned from OpenAI API. There may be a problem with the API or your configuration.',
          );
        }

        const content = [
          {
            type: ContentTypes.IMAGE_URL,
            image_url: {
              url: `data:image/${imageOutputType};base64,${base64Image}`,
            },
          },
        ];

        const file_ids = [v4()];
        const textResponse = [
          {
            type: ContentTypes.TEXT,
            text:
              displayMessage +
              `\n\ngenerated_image_id: "${file_ids[0]}"\nreferenced_image_ids: ["${image_ids.join('", "')}"]`,
          },
        ];
        return [textResponse, { content, file_ids }];
      } catch (error) {
        if (isCodex) {
          return upstreamFailure('edit', error, runnableConfig?.signal);
        }
        return returnValue(formatToolError(error, 'OpenAI image editing'));
      } finally {
        if (abortHandler && derivedSignal) {
          derivedSignal.removeEventListener('abort', abortHandler);
        }
      }
    },
    oaiToolkit.image_edit_oai,
  );

  const tools = [imageGenTool, imageEditTool];
  if (turn) {
    for (const imageTool of tools) {
      const invoke = imageTool.invoke.bind(imageTool);
      const paused = tool(
        async () => [
          'Error processing tool: 本轮修正后参数仍不正确，未向图片服务提交此次请求。请停止调用；若参考图不明确，请询问用户指的是哪张，不要要求重复上传。',
          {},
        ],
        {
          name: imageTool.name,
          description: 'Image call paused',
          schema: { type: 'object', properties: {} },
          responseFormat: 'content_and_artifact',
        },
      );
      imageTool.invoke = async (args, config) => {
        if (turn.invalidCalls >= 2) return paused.invoke({}, config);
        try {
          return await invoke(args, config);
        } catch (error) {
          if (error?.constructor?.name === 'ToolInputParsingException') turn.invalidCalls++;
          throw error;
        }
      };
    }
  }
  return tools;
}

module.exports = createOpenAIImageTools;
