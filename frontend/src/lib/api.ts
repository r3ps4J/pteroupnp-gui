export interface AuthStatus {
	required: boolean;
	authed: boolean;
}

export interface NodeInfo {
	name: string;
	fqdn: string;
}

export interface AppState {
	node: NodeInfo | null;
	localIp: string;
	externalIp: string;
	error?: string;
	restored: string[];
}

export type PortStatus = 'forwarded' | 'pending' | 'missing';

export interface PortEntry {
	port: number;
	proto: string;
	ip: string;
	primary: boolean;
	status: PortStatus;
	since: string | null;
}

export interface ServerEntry {
	name: string;
	identifier: string;
	description: string;
	suspended: boolean;
	memory: number;
	cpu: number;
	disk: number;
	image: string;
	egg: string;
	owner: string;
	created: string;
	ports: PortEntry[];
}

export interface StaleEntry {
	port: number;
	proto: string;
	label: string;
	since: string;
}

export interface ServersResponse {
	servers: ServerEntry[];
	stale: StaleEntry[];
	restored: string[];
}

export interface ActionResponse {
	ok: number;
	failed: number;
}

export interface PortRef {
	port: number;
	proto: string;
}

export class UnauthorizedError extends Error {
	constructor() {
		super('Unauthorized');
	}
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
	const res = await fetch(url, {
		...init,
		headers: {
			'Content-Type': 'application/json',
			...(init?.headers ?? {})
		}
	});
	if (res.status === 401) {
		throw new UnauthorizedError();
	}
	const data = await res.json().catch(() => ({}));
	if (!res.ok) {
		throw new Error(data.error || `HTTP ${res.status}`);
	}
	return data as T;
}

export const api = {
	auth: () => request<AuthStatus>('/api/auth'),
	login: (password: string) =>
		request<{ ok: boolean }>('/api/login', {
			method: 'POST',
			body: JSON.stringify({ password })
		}),
	logout: () => request<{ ok: boolean }>('/api/logout', { method: 'POST' }),
	state: (retry = false) => request<AppState>(retry ? '/api/state?retry=1' : '/api/state'),
	servers: (refresh = false) =>
		request<ServersResponse>(refresh ? '/api/servers?refresh=1' : '/api/servers'),
	forward: (ports: PortRef[]) =>
		request<ActionResponse>('/api/forward', {
			method: 'POST',
			body: JSON.stringify({ ports })
		}),
	remove: (ports: PortRef[]) =>
		request<ActionResponse>('/api/remove', {
			method: 'POST',
			body: JSON.stringify({ ports })
		})
};
