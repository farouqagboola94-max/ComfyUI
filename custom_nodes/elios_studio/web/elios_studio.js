import { app } from "../../scripts/app.js";

const PANEL_STYLE = `
.elios-studio-panel { display: flex; flex-direction: column; height: 100%; color: var(--fg-color, #ddd); font-size: 12px; }
.elios-studio-toolbar { display: flex; gap: 6px; padding: 6px; border-bottom: 1px solid var(--border-color, #444); }
.elios-studio-toolbar select, .elios-studio-toolbar button { background: var(--comfy-input-bg, #222); color: inherit; border: 1px solid var(--border-color, #444); border-radius: 4px; padding: 2px 6px; }
.elios-studio-grid { flex: 1; overflow-y: auto; display: grid; grid-template-columns: repeat(auto-fill, minmax(96px, 1fr)); gap: 6px; padding: 6px; }
.elios-studio-item { position: relative; border-radius: 4px; overflow: hidden; background: #000; aspect-ratio: 1 / 1; }
.elios-studio-item img, .elios-studio-item video { width: 100%; height: 100%; object-fit: cover; display: block; }
.elios-studio-empty { padding: 16px; opacity: 0.6; text-align: center; }
.elios-studio-badge { position: absolute; bottom: 2px; right: 2px; background: rgba(0,0,0,0.6); padding: 0 4px; border-radius: 3px; font-size: 10px; }
`;

function viewUrl(entry) {
	const params = new URLSearchParams({
		filename: entry.filename,
		subfolder: entry.subfolder || "",
		type: entry.folder_type || "output",
	});
	return `/view?${params.toString()}`;
}

async function fetchProjects() {
	try {
		const res = await fetch("/elios_studio/projects");
		if (!res.ok) return [];
		return await res.json();
	} catch (e) {
		return [];
	}
}

async function fetchLibrary(project) {
	try {
		const params = new URLSearchParams({ limit: "200" });
		if (project) params.set("project", project);
		const res = await fetch(`/elios_studio/library?${params.toString()}`);
		if (!res.ok) return [];
		return await res.json();
	} catch (e) {
		return [];
	}
}

function renderGrid(container, entries) {
	container.innerHTML = "";
	if (!entries.length) {
		const empty = document.createElement("div");
		empty.className = "elios-studio-empty";
		empty.textContent = "Nothing saved yet. Run a workflow with an Elios Studio save node.";
		container.appendChild(empty);
		return;
	}
	for (const entry of entries) {
		const item = document.createElement("div");
		item.className = "elios-studio-item";
		item.title = `${entry.project}/${entry.filename}`;
		if (entry.type === "video") {
			const video = document.createElement("video");
			video.src = viewUrl(entry);
			video.muted = true;
			video.loop = true;
			video.playsInline = true;
			video.addEventListener("mouseenter", () => video.play().catch(() => {}));
			video.addEventListener("mouseleave", () => video.pause());
			item.appendChild(video);
		} else {
			const img = document.createElement("img");
			img.src = viewUrl(entry);
			img.loading = "lazy";
			item.appendChild(img);
		}
		const badge = document.createElement("div");
		badge.className = "elios-studio-badge";
		badge.textContent = entry.type;
		item.appendChild(badge);
		item.addEventListener("click", () => window.open(viewUrl(entry), "_blank"));
		container.appendChild(item);
	}
}

function buildPanel() {
	const root = document.createElement("div");
	root.className = "elios-studio-panel";

	const style = document.createElement("style");
	style.textContent = PANEL_STYLE;
	root.appendChild(style);

	const toolbar = document.createElement("div");
	toolbar.className = "elios-studio-toolbar";
	const select = document.createElement("select");
	const allOption = document.createElement("option");
	allOption.value = "";
	allOption.textContent = "All projects";
	select.appendChild(allOption);
	const refreshBtn = document.createElement("button");
	refreshBtn.textContent = "Refresh";
	toolbar.appendChild(select);
	toolbar.appendChild(refreshBtn);
	root.appendChild(toolbar);

	const grid = document.createElement("div");
	grid.className = "elios-studio-grid";
	root.appendChild(grid);

	async function refresh() {
		const [projects, entries] = await Promise.all([fetchProjects(), fetchLibrary(select.value)]);
		const current = select.value;
		select.innerHTML = "";
		select.appendChild(allOption);
		for (const project of projects) {
			const option = document.createElement("option");
			option.value = project;
			option.textContent = project;
			select.appendChild(option);
		}
		select.value = current;
		renderGrid(grid, entries);
	}

	select.addEventListener("change", refresh);
	refreshBtn.addEventListener("click", refresh);
	refresh();

	return root;
}

app.registerExtension({
	name: "elios.studio",
	async setup() {
		if (app.extensionManager?.registerSidebarTab) {
			app.extensionManager.registerSidebarTab({
				id: "elios-studio",
				icon: "pi pi-images",
				title: "Elios Studio",
				tooltip: "Browse everything saved by Elios Studio nodes",
				type: "custom",
				render: (el) => {
					el.appendChild(buildPanel());
				},
			});
			return;
		}

		// Fallback for frontends without sidebar tab registration: a menu
		// button that opens the same panel in a floating dialog.
		const button = document.createElement("button");
		button.textContent = "Elios Studio";
		button.classList.add("comfyui-button");
		button.addEventListener("click", () => {
			const dialogContent = buildPanel();
			dialogContent.style.width = "60vw";
			dialogContent.style.height = "60vh";
			app.ui.dialog.show(dialogContent);
		});
		app.menu?.settingsGroup?.element?.before(button);
	},
});
