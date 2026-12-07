import type { TAttachment, TMessageContentParts } from 'librechat-data-provider';
import { getStandardToolCall } from '../../live';
import Waiting from './Waiting';

export default function Hoisted({ parts, attachments }: {
  parts: ReadonlyArray<TMessageContentParts | undefined>; attachments?: TAttachment[];
}) {
  return <>{parts.map((part, idx) => {
    const call = part && getStandardToolCall(part);
    if (!call?.name || !['image_gen_oai', 'image_edit_oai', 'gemini_image_gen'].includes(call.name) ||
        call.runStepStatus != null || call.output || call.progress === 1 ||
        attachments?.some((a) => a.toolCallId === call.id && 'filepath' in a && a.filepath)) return null;
    return <Waiting key={call.id ?? idx} width="420px" height="420px" progress={call.progress ?? 0.1} />;
  })}</>;
}
