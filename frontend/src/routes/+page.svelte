<script lang="ts">
	import { onMount } from 'svelte';
	import { SvelteSet } from 'svelte/reactivity';
	import { toast } from 'svelte-sonner';
	import RefreshCw from '@lucide/svelte/icons/refresh-cw';
	import LogOut from '@lucide/svelte/icons/log-out';
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import Search from '@lucide/svelte/icons/search';
	import AlertCircle from '@lucide/svelte/icons/alert-circle';
	import LoaderCircle from '@lucide/svelte/icons/loader-circle';
	import {
		api,
		UnauthorizedError,
		type AppState,
		type AuthStatus,
		type PortEntry,
		type PortRef,
		type ServerEntry,
		type StaleEntry
	} from '#lib/api.js';
	import { Button } from '#lib/components/ui/button/index.js';
	import * as Card from '#lib/components/ui/card/index.js';
	import * as Table from '#lib/components/ui/table/index.js';
	import { Badge } from '#lib/components/ui/badge/index.js';
	import { Input } from '#lib/components/ui/input/index.js';
	import * as Tabs from '#lib/components/ui/tabs/index.js';
	import * as Collapsible from '#lib/components/ui/collapsible/index.js';
	import { Checkbox } from '#lib/components/ui/checkbox/index.js';
	import { Skeleton } from '#lib/components/ui/skeleton/index.js';

	type FilterTab = 'all' | 'forwarded' | 'not-forwarded';

	let auth = $state<AuthStatus | null>(null);
	let passwordInput = $state('');
	let loggingIn = $state(false);

	let appState = $state<AppState | null>(null);
	let servers = $state<ServerEntry[]>([]);
	let stale = $state<StaleEntry[]>([]);
	let initialLoading = $state(true);
	let refreshing = $state(false);
	let fetchError = $state<string | null>(null);

	let query = $state('');
	let filter = $state<FilterTab>('all');
	let openServers = new SvelteSet<string>();
	let busyKeys = new SvelteSet<string>();
	let selectedKeys = new SvelteSet<string>();

	const portKey = (p: PortRef) => `${p.port}:${p.proto}`;

	function togglePort(p: PortRef, checked: boolean) {
		const k = portKey(p);
		if (checked) selectedKeys.add(k);
		else selectedKeys.delete(k);
	}

	function toggleServerPorts(ports: PortEntry[], checked: boolean) {
		for (const p of ports) {
			togglePort(p, checked);
		}
	}

	function isBusy(p: PortRef): boolean {
		return busyKeys.has(portKey(p));
	}

	function isServerBusy(srv: ServerEntry): boolean {
		return srv.ports.some((p) => isBusy(p));
	}

	function fmtMb(v: number): string {
		if (!v) return 'Unlimited';
		return v >= 1024 ? `${Number((v / 1024).toFixed(2))} GB` : `${v} MB`;
	}

	function fmtSince(ts: string | null): string {
		if (!ts) return '–';
		const d = new Date(ts);
		return Number.isNaN(d.getTime()) ? ts : d.toLocaleString();
	}

	function shortImage(img: string): string {
		if (!img) return '–';
		const parts = img.split('/');
		return parts[parts.length - 1] || img;
	}

	function toastRestored(list: string[]) {
		if (list.length > 0) {
			toast.info(`Restored on router: ${list.join(', ')}`);
		}
	}

	async function loadAll(opts: { refresh?: boolean; retry?: boolean } = {}) {
		if (opts.refresh) refreshing = true;
		fetchError = null;
		try {
			const state = await api.state(Boolean(opts.retry));
			appState = state;
			toastRestored(state.restored ?? []);

			if (state.error) {
				servers = [];
				stale = [];
				return;
			}

			const data = await api.servers(Boolean(opts.refresh));
			servers = data.servers ?? [];
			stale = data.stale ?? [];
			toastRestored(data.restored ?? []);
		} catch (e) {
			if (e instanceof UnauthorizedError) {
				auth = { required: true, authed: false };
				return;
			}
			fetchError = e instanceof Error ? e.message : 'Failed to load data';
		} finally {
			initialLoading = false;
			refreshing = false;
		}
	}

	onMount(async () => {
		try {
			auth = await api.auth();
			if (!auth.required || auth.authed) {
				await loadAll();
			} else {
				initialLoading = false;
			}
		} catch (e) {
			fetchError = e instanceof Error ? e.message : 'Failed to connect to backend';
			initialLoading = false;
		}
	});

	async function handleLogin(e: SubmitEvent) {
		e.preventDefault();
		if (loggingIn) return;
		loggingIn = true;
		try {
			await api.login(passwordInput);
			passwordInput = '';
			auth = { required: true, authed: true };
			initialLoading = true;
			await loadAll();
		} catch {
			toast.error('Wrong password');
		} finally {
			loggingIn = false;
		}
	}

	async function handleLogout() {
		try {
			await api.logout();
			auth = { required: true, authed: false };
			appState = null;
			servers = [];
			stale = [];
		} catch (e) {
			toast.error(e instanceof Error ? e.message : 'Logout failed');
		}
	}

	async function runAction(action: 'forward' | 'remove', ports: PortRef[]) {
		if (ports.length === 0) return;
		const keys = ports.map(portKey);
		for (const k of keys) busyKeys.add(k);
		try {
			const res = action === 'forward' ? await api.forward(ports) : await api.remove(ports);
			const verb = action === 'forward' ? 'Forwarded' : 'Removed';
			if (res.failed > 0) {
				toast.warning(`${verb} ${res.ok}, ${res.failed} failed`);
			} else {
				toast.success(`${verb} ${res.ok} port${res.ok === 1 ? '' : 's'}`);
			}
			for (const k of keys) selectedKeys.delete(k);
			await loadAll();
		} catch (e) {
			if (e instanceof UnauthorizedError) {
				auth = { required: true, authed: false };
				return;
			}
			toast.error(e instanceof Error ? e.message : 'Action failed');
		} finally {
			for (const k of keys) busyKeys.delete(k);
		}
	}

	const summary = $derived.by(() => {
		let forwarded = 0;
		let pending = 0;
		let missing = 0;
		for (const srv of servers) {
			for (const p of srv.ports) {
				if (p.status === 'forwarded') forwarded++;
				else if (p.status === 'missing') missing++;
				else pending++;
			}
		}
		return { forwarded, pending, missing, stale: stale.length };
	});

	function matchesPort(srv: ServerEntry, p: PortEntry, q: string): boolean {
		if (q && !srv.name.toLowerCase().includes(q) && !String(p.port).includes(q)) {
			return false;
		}
		if (filter === 'forwarded') return p.status === 'forwarded';
		if (filter === 'not-forwarded') return p.status !== 'forwarded';
		return true;
	}

	const filteredServers = $derived.by(() => {
		const q = query.trim().toLowerCase();
		return servers
			.map((srv) => {
				const visiblePorts = srv.ports.filter((p) => matchesPort(srv, p, q));
				const selectedPorts = visiblePorts.filter((p) => selectedKeys.has(portKey(p)));
				const hasSelection = selectedPorts.length > 0;
				const allSelected =
					visiblePorts.length > 0 && selectedPorts.length === visiblePorts.length;
				const someSelected = hasSelection && !allSelected;
				const toForward = srv.ports.filter((p) => p.status !== 'forwarded');
				const toRemove = srv.ports.filter((p) => p.status !== 'pending');
				const forwardTargets = hasSelection
					? selectedPorts.filter((p) => p.status !== 'forwarded')
					: toForward;
				const removeTargets = hasSelection
					? selectedPorts.filter((p) => p.status !== 'pending')
					: toRemove;
				return {
					server: srv,
					visiblePorts,
					forwardedCount: srv.ports.filter((p) => p.status === 'forwarded').length,
					hasSelection,
					allSelected,
					someSelected,
					forwardTargets,
					removeTargets
				};
			})
			.filter((entry) => entry.visiblePorts.length > 0);
	});

	const searching = $derived(query.trim().length > 0);

	function isServerOpen(name: string): boolean {
		return searching || openServers.has(name);
	}

	function setServerOpen(name: string, open: boolean) {
		if (open) openServers.add(name);
		else openServers.delete(name);
	}

	const STATUS_BADGE: Record<PortEntry['status'], { label: string; cls: string }> = {
		forwarded: {
			label: 'Forwarded',
			cls: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/25'
		},
		pending: {
			label: 'Not forwarded',
			cls: 'bg-neutral-500/15 text-neutral-400 border-neutral-500/25'
		},
		missing: {
			label: 'Missing on router',
			cls: 'bg-amber-500/15 text-amber-400 border-amber-500/25'
		}
	};
</script>

{#if auth === null}
	<div class="mx-auto max-w-5xl px-4 py-6 space-y-5">
		<Skeleton class="h-10 w-56" />
		<div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
			<Skeleton class="h-20" />
			<Skeleton class="h-20" />
			<Skeleton class="h-20" />
			<Skeleton class="h-20" />
		</div>
		<Skeleton class="h-24" />
	</div>
{:else if auth.required && !auth.authed}
	<div class="min-h-screen flex items-center justify-center px-4">
		<Card.Root class="w-full max-w-sm">
			<Card.Header>
				<Card.Title class="text-lg">
					🔌 Welcome to PteroUPnP
				</Card.Title>
				<Card.Description>Enter the password to manage your port forwards.</Card.Description>
			</Card.Header>
			<Card.Content>
				<form onsubmit={handleLogin} class="space-y-3">
					<Input
						type="password"
						placeholder="Password"
						bind:value={passwordInput}
						autocomplete="current-password"
						autofocus
					/>
					<Button type="submit" class="w-full" disabled={loggingIn || !passwordInput}>
						{#if loggingIn}
							<LoaderCircle class="size-4 mr-1.5 animate-spin" />
						{/if}
						Unlock
					</Button>
				</form>
			</Card.Content>
		</Card.Root>
	</div>
{:else}
	<main class="mx-auto max-w-5xl px-4 py-6 space-y-5">
		<!-- Header -->
		<header class="flex items-center justify-between gap-4">
			<div>
				<h1 class="text-xl font-semibold tracking-tight">
					🔌 PteroUPnP
				</h1>
				{#if appState?.node}
					<p class="text-xs text-muted-foreground mt-0.5">
						{appState.node.name} ({appState.node.fqdn}) · {appState.localIp} → {appState.externalIp}
					</p>
				{:else if !initialLoading && (appState?.error || fetchError)}
					<p class="text-xs text-muted-foreground mt-0.5">Gateway or panel unavailable</p>
				{/if}
			</div>
			<div class="flex items-center gap-2">
				<Button
					variant="outline"
					size="sm"
					onclick={() => loadAll({ refresh: true, retry: Boolean(appState?.error || fetchError) })}
					disabled={refreshing}
				>
					<RefreshCw class="size-3.5 mr-1.5 {refreshing ? 'animate-spin' : ''}" />
					Refresh
				</Button>
				{#if auth.required}
					<Button variant="ghost" size="sm" onclick={handleLogout}>
						<LogOut class="size-3.5 mr-1.5" />
						Logout
					</Button>
				{/if}
			</div>
		</header>

		{#if initialLoading}
			<div class="grid grid-cols-2 sm:grid-cols-4 gap-3">
				<Skeleton class="h-20" />
				<Skeleton class="h-20" />
				<Skeleton class="h-20" />
				<Skeleton class="h-20" />
			</div>
			<Skeleton class="h-9 w-full" />
			<Skeleton class="h-16 w-full" />
			<Skeleton class="h-16 w-full" />
		{:else if appState?.error || fetchError}
			<Card.Root class="border-destructive/40">
				<Card.Content class="flex items-center justify-between gap-4 py-4">
					<div class="flex items-start gap-3">
						<AlertCircle class="size-5 text-destructive shrink-0 mt-0.5" />
						<div>
							<p class="text-sm font-medium">Connection issue</p>
							<p class="text-xs text-muted-foreground mt-0.5">
								{appState?.error || fetchError}
							</p>
						</div>
					</div>
					<Button
						variant="outline"
						size="sm"
						onclick={() => loadAll({ retry: true })}
						disabled={refreshing}
					>
						Retry
					</Button>
				</Card.Content>
			</Card.Root>
		{:else}
			<!-- Summary cards -->
			<section class="grid grid-cols-2 sm:grid-cols-4 gap-3">
				<Card.Root class="py-3 gap-1">
					<Card.Header class="px-4 py-0">
						<Card.Description class="text-xs">✅ Forwarded</Card.Description>
					</Card.Header>
					<Card.Content class="px-4 py-0">
						<p class="text-2xl font-semibold tabular-nums">{summary.forwarded}</p>
					</Card.Content>
				</Card.Root>
				<Card.Root class="py-3 gap-1">
					<Card.Header class="px-4 py-0">
						<Card.Description class="text-xs">⬜ Not forwarded</Card.Description>
					</Card.Header>
					<Card.Content class="px-4 py-0">
						<p class="text-2xl font-semibold tabular-nums">{summary.pending}</p>
					</Card.Content>
				</Card.Root>
				<Card.Root class="py-3 gap-1">
					<Card.Header class="px-4 py-0">
						<Card.Description class="text-xs">⚠️ Missing on router</Card.Description>
					</Card.Header>
					<Card.Content class="px-4 py-0">
						<p class="text-2xl font-semibold tabular-nums">{summary.missing}</p>
					</Card.Content>
				</Card.Root>
				<Card.Root class="py-3 gap-1">
					<Card.Header class="px-4 py-0">
						<Card.Description class="text-xs">🗑️ Stale</Card.Description>
					</Card.Header>
					<Card.Content class="px-4 py-0">
						<p class="text-2xl font-semibold tabular-nums">{summary.stale}</p>
					</Card.Content>
				</Card.Root>
			</section>

			<!-- Toolbar -->
			<section class="flex flex-col sm:flex-row sm:items-center gap-3">
				<div class="relative flex-1">
					<Search class="size-4 text-muted-foreground absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
					<Input
						bind:value={query}
						placeholder="Search server or port..."
						class="h-9 pl-8"
					/>
				</div>
				<Tabs.Root bind:value={filter}>
					<Tabs.List class="h-9!">
						<Tabs.Trigger value="all">All</Tabs.Trigger>
						<Tabs.Trigger value="forwarded">Forwarded</Tabs.Trigger>
						<Tabs.Trigger value="not-forwarded">Not forwarded</Tabs.Trigger>
					</Tabs.List>
				</Tabs.Root>
			</section>

			<!-- Server list -->
			{#if filteredServers.length === 0}
				<Card.Root>
					<Card.Content class="py-8 text-center text-sm text-muted-foreground">
						No servers match the current filter.
					</Card.Content>
				</Card.Root>
			{:else}
				<section class="space-y-3">
					{#each filteredServers as { server, visiblePorts, forwardedCount, hasSelection, allSelected, someSelected, forwardTargets, removeTargets } (server.name)}
						<Card.Root class="py-0 gap-0 overflow-hidden">
							<Collapsible.Root
								open={isServerOpen(server.name)}
								onOpenChange={(next) => setServerOpen(server.name, next)}
							>
								<Collapsible.Trigger
									class="flex w-full items-center justify-between gap-3 px-4 py-3 text-left hover:bg-muted/40 transition-colors cursor-pointer"
								>
									<div class="flex items-center gap-2.5 min-w-0">
										<span class="font-medium text-sm truncate">{server.name}</span>
										{#if server.egg}
											<span class="text-xs text-muted-foreground truncate hidden sm:inline">
												{server.egg}
											</span>
										{/if}
									</div>
									<div class="flex items-center gap-2.5 shrink-0">
										<Badge variant="secondary" class="tabular-nums">
											{forwardedCount}/{server.ports.length} forwarded
										</Badge>
										<ChevronDown
											class="size-4 text-muted-foreground transition-transform duration-200 {isServerOpen(server.name) ? 'rotate-180' : ''}"
										/>
									</div>
								</Collapsible.Trigger>

								<Collapsible.Content class="border-t px-4 py-4 space-y-4">
									<!-- Overview + per-server bulk actions -->
									<div class="flex flex-col sm:flex-row sm:items-start justify-between gap-4">
										<div class="flex-1 space-y-2">
											<div class="grid grid-cols-2 sm:grid-cols-4 gap-x-6 gap-y-2.5">
												<div>
													<div class="text-[11px] uppercase tracking-wider text-muted-foreground">Server ID</div>
													<div class="text-sm font-medium font-mono">{server.identifier || '–'}</div>
												</div>
												<div>
													<div class="text-[11px] uppercase tracking-wider text-muted-foreground">Owner</div>
													<div class="text-sm font-medium truncate">{server.owner || '–'}</div>
												</div>
												<div>
													<div class="text-[11px] uppercase tracking-wider text-muted-foreground">Egg</div>
													<div class="text-sm font-medium truncate">{server.egg || '–'}</div>
												</div>
												<div>
													<div class="text-[11px] uppercase tracking-wider text-muted-foreground">State</div>
													<div class="mt-0.5">
														{#if server.suspended}
															<Badge variant="destructive">Suspended</Badge>
														{:else}
															<Badge class="bg-emerald-500/15 text-emerald-400 border-emerald-500/25">Active</Badge>
														{/if}
													</div>
												</div>
												<div>
													<div class="text-[11px] uppercase tracking-wider text-muted-foreground">RAM</div>
													<div class="text-sm font-medium">{fmtMb(server.memory)}</div>
												</div>
												<div>
													<div class="text-[11px] uppercase tracking-wider text-muted-foreground">CPU</div>
													<div class="text-sm font-medium">{server.cpu ? `${server.cpu}%` : 'Unlimited'}</div>
												</div>
												<div>
													<div class="text-[11px] uppercase tracking-wider text-muted-foreground">Disk</div>
													<div class="text-sm font-medium">{fmtMb(server.disk)}</div>
												</div>
												<div>
													<div class="text-[11px] uppercase tracking-wider text-muted-foreground">Created</div>
													<div class="text-sm font-medium">{server.created || '–'}</div>
												</div>
												<div>
													<div class="text-[11px] uppercase tracking-wider text-muted-foreground">Image</div>
													<div class="text-sm font-medium truncate" title={server.image}>
														{shortImage(server.image)}
													</div>
												</div>
											</div>
											{#if server.description}
												<p class="text-xs text-muted-foreground">{server.description}</p>
											{/if}
										</div>

										<div class="flex items-center gap-2 shrink-0">
											{#if hasSelection}
												<Button
													size="sm"
													disabled={isServerBusy(server) || forwardTargets.length === 0}
													onclick={() => runAction('forward', forwardTargets)}
												>
													Forward selected{forwardTargets.length > 0 ? ` (${forwardTargets.length})` : ''}
												</Button>
												<Button
													variant="destructive"
													size="sm"
													disabled={isServerBusy(server) || removeTargets.length === 0}
													onclick={() => runAction('remove', removeTargets)}
												>
													Remove selected{removeTargets.length > 0 ? ` (${removeTargets.length})` : ''}
												</Button>
											{:else}
												<Button
													size="sm"
													disabled={isServerBusy(server) || forwardTargets.length === 0}
													onclick={() => runAction('forward', forwardTargets)}
												>
													Forward all
												</Button>
												<Button
													variant="destructive"
													size="sm"
													disabled={isServerBusy(server) || removeTargets.length === 0}
													onclick={() => runAction('remove', removeTargets)}
												>
													Remove all
												</Button>
											{/if}
										</div>
									</div>

									<!-- Ports table -->
									<div class="rounded-md border">
										<Table.Root>
											<Table.Header>
												<Table.Row>
													<Table.Head class="w-10">
														<Checkbox
															checked={allSelected}
															indeterminate={someSelected}
															onCheckedChange={(v) => toggleServerPorts(visiblePorts, Boolean(v))}
															aria-label="Select all ports"
														/>
													</Table.Head>
													<Table.Head class="w-24">Port</Table.Head>
													<Table.Head class="w-20">Protocol</Table.Head>
													<Table.Head>Bind IP</Table.Head>
													<Table.Head class="w-24">Primary</Table.Head>
													<Table.Head>Status</Table.Head>
													<Table.Head>Forwarded since</Table.Head>
													<Table.Head class="w-28">Action</Table.Head>
												</Table.Row>
											</Table.Header>
											<Table.Body>
												{#each visiblePorts as p (portKey(p))}
													<Table.Row>
														<Table.Cell>
															<Checkbox
																checked={selectedKeys.has(portKey(p))}
																onCheckedChange={(v) => togglePort(p, Boolean(v))}
																aria-label="Select port {p.port} {p.proto}"
															/>
														</Table.Cell>
														<Table.Cell class="text-right tabular-nums font-medium">
															{p.port}
														</Table.Cell>
														<Table.Cell>{p.proto}</Table.Cell>
														<Table.Cell class="font-mono text-xs">{p.ip}</Table.Cell>
														<Table.Cell>
															{#if p.primary}
																<Badge variant="secondary">Primary</Badge>
															{/if}
														</Table.Cell>
														<Table.Cell>
															<Badge class={STATUS_BADGE[p.status].cls}>
																{STATUS_BADGE[p.status].label}
															</Badge>
														</Table.Cell>
														<Table.Cell class="text-xs text-muted-foreground">
															{fmtSince(p.since)}
														</Table.Cell>
														<Table.Cell>
															{#if p.status === 'forwarded'}
																<Button
																	variant="outline"
																	size="xs"
																	disabled={isBusy(p)}
																	onclick={() => runAction('remove', [p])}
																>
																	{#if isBusy(p)}
																		<LoaderCircle class="size-3 mr-1 animate-spin" />
																	{/if}
																	Remove
																</Button>
															{:else}
																<Button
																	size="xs"
																	disabled={isBusy(p)}
																	onclick={() => runAction('forward', [p])}
																>
																	{#if isBusy(p)}
																		<LoaderCircle class="size-3 mr-1 animate-spin" />
																	{/if}
																	Forward
																</Button>
															{/if}
														</Table.Cell>
													</Table.Row>
												{/each}
											</Table.Body>
										</Table.Root>
									</div>
								</Collapsible.Content>
							</Collapsible.Root>
						</Card.Root>
					{/each}
				</section>
			{/if}

			<!-- Stale mappings -->
			{#if stale.length > 0}
				<Card.Root class="py-4 gap-3">
					<Card.Header class="px-4 py-0">
						<Card.Title class="text-sm font-medium">
							Stale mappings (no longer in panel)
						</Card.Title>
					</Card.Header>
					<Card.Content class="px-4 py-0">
						<div class="rounded-md border">
							<Table.Root>
								<Table.Header>
									<Table.Row>
										<Table.Head class="w-24">Port</Table.Head>
										<Table.Head class="w-20">Protocol</Table.Head>
										<Table.Head>Label</Table.Head>
										<Table.Head>Since</Table.Head>
										<Table.Head class="w-28">Action</Table.Head>
									</Table.Row>
								</Table.Header>
								<Table.Body>
									{#each stale as item (portKey(item))}
										<Table.Row>
											<Table.Cell class="text-right tabular-nums font-medium">
												{item.port}
											</Table.Cell>
											<Table.Cell>{item.proto}</Table.Cell>
											<Table.Cell class="text-xs">{item.label}</Table.Cell>
											<Table.Cell class="text-xs text-muted-foreground">
												{fmtSince(item.since)}
											</Table.Cell>
											<Table.Cell>
												<Button
													variant="destructive"
													size="xs"
													disabled={isBusy(item)}
													onclick={() => runAction('remove', [item])}
												>
													{#if isBusy(item)}
														<LoaderCircle class="size-3 mr-1 animate-spin" />
													{/if}
													Remove
												</Button>
											</Table.Cell>
										</Table.Row>
									{/each}
								</Table.Body>
							</Table.Root>
						</div>
					</Card.Content>
				</Card.Root>
			{/if}
		{/if}
	</main>
{/if}
