import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import tailwindcss from '@tailwindcss/vite';
import { defineConfig, loadEnv, type Plugin } from 'vite';

interface MockReq {
	url?: string;
	method?: string;
	on: (event: string, cb: (chunk?: { toString(): string }) => void) => void;
}

interface MockRes {
	statusCode: number;
	setHeader: (name: string, value: string) => void;
	end: (body: string) => void;
}

function mockApiPlugin(): Plugin {
	const servers = [
		{
			name: 'ARK Genesis Ascended',
			identifier: 'b3a2287d',
			description: 'PvE cluster map with cross-ARK travel enabled',
			suspended: false,
			memory: 0,
			cpu: 0,
			disk: 0,
			image: 'ghcr.io/pelican-eggs/yolks:steamcmd',
			egg: 'ARK: Survival Ascended',
			owner: 'jasper',
			created: '2026-10-14',
			ports: [
				{ port: 7777, proto: 'TCP', ip: '192.168.178.206', primary: true, status: 'forwarded', since: '2026-12-24T18:30:00Z' },
				{ port: 7777, proto: 'UDP', ip: '192.168.178.206', primary: true, status: 'forwarded', since: '2026-12-24T18:30:00Z' },
				{ port: 7778, proto: 'TCP', ip: '192.168.178.206', primary: false, status: 'pending', since: null },
				{ port: 7778, proto: 'UDP', ip: '192.168.178.206', primary: false, status: 'pending', since: null },
				{ port: 27015, proto: 'UDP', ip: '192.168.178.206', primary: false, status: 'missing', since: '2026-12-20T12:00:00Z' }
			]
		},
		{
			name: 'Minecraft SMP',
			identifier: 'f91c04a2',
			description: '',
			suspended: false,
			memory: 8192,
			cpu: 400,
			disk: 20480,
			image: 'ghcr.io/pterodactyl/yolks:java_21',
			egg: 'Paper',
			owner: 'jasper',
			created: '2026-11-02',
			ports: [
				{ port: 25565, proto: 'TCP', ip: '192.168.178.206', primary: true, status: 'forwarded', since: '2026-12-23T09:15:00Z' },
				{ port: 25565, proto: 'UDP', ip: '192.168.178.206', primary: true, status: 'pending', since: null }
			]
		}
	];
	let stale = [
		{ port: 19132, proto: 'UDP', label: '192.168.178.206:19132 (Old Bedrock)', since: '2026-12-10T14:20:00Z' }
	];

	return {
		name: 'mock-api',
		configureServer(server) {
			server.middlewares.use('/api', (rawReq, rawRes, next) => {
				const req = rawReq as unknown as MockReq;
				const res = rawRes as unknown as MockRes;
				const url = req.url?.split('?')[0] ?? '/';
				const send = (status: number, data: unknown) => {
					res.statusCode = status;
					res.setHeader('Content-Type', 'application/json');
					res.end(JSON.stringify(data));
				};

				if (req.method === 'GET' && url === '/auth') {
					return send(200, { required: false, authed: true });
				}
				if (req.method === 'GET' && url === '/state') {
					return send(200, {
						node: { name: 'eu-node-01', fqdn: 'node1.example.com' },
						localIp: '192.168.178.206',
						externalIp: '203.0.113.42',
						restored: []
					});
				}
				if (req.method === 'GET' && url === '/servers') {
					return send(200, { servers, stale, restored: [] });
				}
				if (req.method === 'POST' && (url === '/forward' || url === '/remove')) {
					let raw = '';
					req.on('data', (chunk) => {
						if (chunk) raw += chunk.toString();
					});
					req.on('end', () => {
						const body = JSON.parse(raw || '{}') as { ports?: { port: number; proto: string }[] };
						const targets = body.ports ?? [];
						let ok = 0;
						for (const t of targets) {
							for (const s of servers) {
								for (const p of s.ports) {
									if (p.port === t.port && p.proto === t.proto) {
										if (url === '/forward' && p.status !== 'forwarded') {
											p.status = 'forwarded';
											p.since = p.since ?? new Date().toISOString();
											ok++;
										} else if (url === '/remove' && p.status !== 'pending') {
											p.status = 'pending';
											p.since = null;
											ok++;
										}
									}
								}
							}
							if (url === '/remove') {
								const before = stale.length;
								stale = stale.filter((x) => !(x.port === t.port && x.proto === t.proto));
								if (stale.length < before) ok++;
							}
						}
						send(200, { ok, failed: 0 });
					});
					return;
				}
				next();
			});
		}
	};
}

export default defineConfig(({ mode }) => {
	const env = loadEnv(mode, '.', 'VITE_');
	const useMock = env.VITE_MOCK === '1';

	return {
		plugins: [
			tailwindcss(),
			sveltekit({
				compilerOptions: {
					runes: ({ filename }) =>
						filename.split(/[/\\]/).includes('node_modules') ? undefined : true
				},
				adapter: adapter({
					fallback: 'index.html'
				})
			}),
			...(useMock ? [mockApiPlugin()] : [])
		],
		server: useMock
			? undefined
			: {
					proxy: {
						'/api': 'http://localhost:8180'
					}
				}
	};
});
