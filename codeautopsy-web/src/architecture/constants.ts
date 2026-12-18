/** architecture/constants.ts — words and small values shared by the architecture screens. */
import type { Category, Resolution, SourceLink, ViewName } from './types';

export interface Transform { x: number; y: number; k: number }
export const HEADER_H = 40;

export const VIEWS: { id: ViewName; label: string; question: string }[] = [
  { id: 'components', label: 'Components', question: 'How is the code divided, and what depends on what?' },
  { id: 'context', label: 'System context', question: 'What does the application interact with?' },
  { id: 'flow', label: 'Request flow', question: 'What can one entry point reach?' },
  { id: 'deployment', label: 'Deployment', question: 'What do Docker, Kubernetes and CI files configure?' },
];

export const CATEGORY: Record<Category, string> = {
  component: 'Component', module: 'File', symbol: 'Function or class', entry: 'Entry point', interface: 'Incoming interface', data: 'Data store', messaging: 'Queue or broker',
  external: 'External service', internal_endpoint: 'Internal endpoint', unknown_destination: 'Destination not known', infrastructure: 'Configured infrastructure', automation: 'Automation (CI)', collapsed: 'Several items in one node',
};

export const RELATION: Record<string, string> = {
  imports: 'imports', depends_on: 'depends on', calls: 'calls', inherits: 'extends', reads_from: 'reads', writes_to: 'writes', connects_to: 'connects to', calls_external: 'sends requests to', publishes_to: 'publishes to',
  consumes_from: 'consumes from', enqueues: 'enqueues', schedules: 'schedules', serves_route: 'handled by', starts: 'starts', delivers_to: 'delivers to', mounts: 'mounts', configured_by: 'configured by', built_from: 'built from',
};

export const STATE: Record<Resolution, { label: string; text: string }> = {
  established: { label: 'Established', text: 'Follows from the source code or a configuration file by a fixed rule.' },
  mixed: { label: 'Established, partly inferred', text: 'At least one supporting fact is established. Others are inferred; they are listed separately below.' },
  inferred: { label: 'Inferred', text: 'No supporting fact is established. A documented heuristic suggests this link; it can be wrong.' },
};

export const ENTRY_TYPE: Record<string, string> = {
  http_route: 'HTTP routes', cli_command: 'Commands', worker_task: 'Queue tasks', event_consumer: 'Event consumers', scheduled_task: 'Scheduled tasks', application_init: 'Application start', ui_mount: 'User interface', main_module: 'Scripts',
};

/** "src/app.py:10-12": what "Copy reference" copies, and how places are written everywhere. */
export function place(s: SourceLink): string {
  if (!s.start_line) return s.file;
  return `${s.file}:${s.start_line}${s.end_line && s.end_line !== s.start_line ? `-${s.end_line}` : ''}`;
}
