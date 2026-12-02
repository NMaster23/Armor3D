import { useEffect, useId, useState } from "react";
import "./App.css";
import { invoke } from "@tauri-apps/api/core";
import {
  ArrowRotateLeft,
  Check,
  FolderOpen,
  Minus,
  TrashBin,
  TriangleExclamation,
  Xmark,
} from "@gravity-ui/icons";
import { listen } from "@tauri-apps/api/event";
import { getCurrentWebviewWindow } from "@tauri-apps/api/webviewWindow";
import armor3dIcon from "./assets/armor3d.png";
import polylineTool from "./assets/tools/polylinez.png";
import curveTool from "./assets/tools/curvez.png";
import joinTool from "./assets/tools/joinz.png";
import explodeTool from "./assets/tools/explode.png";
import rectangleTool from "./assets/tools/rectangle.png";
import textTool from "./assets/tools/text.png";

type Screen = "setup" | "uninstall-confirm" | "installing" | "uninstalling";

interface InstallPaths {
  default_dir: string;
  desktop_dir: string;
  start_menu_dir: string;
}

interface DiskSpaceInfo {
  free: number;
  required: number;
  enough: boolean;
}

interface InstallStatus {
  install_dir: string;
  version: string;
}

interface ProgressPayload {
  progress: number;
  msg: string;
  downloaded: number;
  total: number;
  speed_bps: number;
  stage: string;
}

const INSTALL_STAGES = [
  { id: "prepare", label: "Verify disk space and target folder" },
  { id: "download", label: "Download Armor3D.exe from GitHub Releases" },
  { id: "install", label: "Replace executable and verify file write" },
  { id: "config", label: "Write config.json and seed ui_settings.json" },
  { id: "register", label: "Install Uninstall.exe and register with Windows" },
  { id: "shortcuts", label: "Create requested Windows shortcuts" },
  { id: "finished", label: "Ready to launch" },
];

const UNINSTALL_STAGES = [
  { id: "prepare", label: "Locate installed Armor3D files" },
  { id: "remove", label: "Delete Armor3D.exe" },
  { id: "shortcuts", label: "Remove Desktop and Start Menu shortcuts" },
  { id: "register", label: "Remove Windows Apps & Features entry" },
  { id: "config", label: "Clean up configuration files" },
  { id: "cleanup", label: "Remove uninstaller and empty folder" },
  { id: "finished", label: "Uninstall complete" },
];

const HANDMADE_TOOLS = [
  { name: "Polyline", src: polylineTool },
  { name: "Curve", src: curveTool },
  { name: "Join", src: joinTool },
  { name: "Explode", src: explodeTool },
  { name: "Rectangle", src: rectangleTool },
  { name: "Text", src: textTool },
];

function formatBytes(bytes: number): string {
  if (bytes <= 0) return "0.0 MB";
  const mb = bytes / (1024 * 1024);
  if (mb >= 1024) return `${(mb / 1024).toFixed(2)} GB`;
  return `${mb.toFixed(1)} MB`;
}

function getDriveLabel(path: string): string {
  const match = path.match(/^([A-Za-z]:)/);
  return match ? match[1].toUpperCase() : "Drive";
}

function App() {
  const desktopId = useId();
  const startMenuId = useId();
  const removeDataId = useId();
  const progressLabelId = useId();

  const [screen, setScreen] = useState<Screen>("setup");
  const [launchedAsUninstall, setLaunchedAsUninstall] = useState(false);
  const [initializing, setInitializing] = useState(true);
  const [existingInstall, setExistingInstall] = useState<InstallStatus | null>(null);

  const [installPath, setInstallPath] = useState("");
  const [freeBytes, setFreeBytes] = useState<number | null>(null);
  const [requiredBytes, setRequiredBytes] = useState<number>(1024 * 1024 * 1024);
  const [diskEnough, setDiskEnough] = useState(true);
  const [checkingDisk, setCheckingDisk] = useState(false);
  const [diskError, setDiskError] = useState<string | null>(null);

  const [createDesktop, setCreateDesktop] = useState(true);
  const [createStart, setCreateStart] = useState(true);
  const [removeUserData, setRemoveUserData] = useState(false);

  const [progress, setProgress] = useState(0);
  const [statusMsg, setStatusMsg] = useState("Waiting to start");
  const [stage, setStage] = useState("prepare");
  const [downloaded, setDownloaded] = useState(0);
  const [total, setTotal] = useState(0);
  const [speedBps, setSpeedBps] = useState(0);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [completionAnnouncement, setCompletionAnnouncement] = useState("");
  const [isWorking, setIsWorking] = useState(false);
  const [cancelling, setCancelling] = useState(false);

  const appWindow = getCurrentWebviewWindow();

  const refreshDiskSpace = async (path: string) => {
    setCheckingDisk(true);
    setDiskError(null);
    try {
      const info = await invoke<DiskSpaceInfo>("check_disk_space", {
        targetPath: path,
      });
      setFreeBytes(info.free);
      setRequiredBytes(info.required);
      setDiskEnough(info.enough);
    } catch (err) {
      setFreeBytes(null);
      setDiskEnough(false);
      setDiskError(`Could not check disk space: ${String(err)}`);
    } finally {
      setCheckingDisk(false);
    }
  };

  useEffect(() => {
    let active = true;

    (async () => {
      try {
        const [mode, status, paths] = await Promise.all([
          invoke<string>("get_launch_mode"),
          invoke<InstallStatus | null>("get_install_status"),
          invoke<InstallPaths>("get_default_paths"),
        ]);

        if (!active) return;

        if (mode === "uninstall") {
          setLaunchedAsUninstall(true);
          setScreen("uninstall-confirm");
        }
        setExistingInstall(status);

        const initialPath = status?.install_dir || paths.default_dir;
        setInstallPath(initialPath);
        await refreshDiskSpace(initialPath);
      } catch (err) {
        if (active) {
          setErrorMsg(`Setup failed to initialize: ${String(err)}`);
        }
      } finally {
        if (active) {
          setInitializing(false);
        }
      }
    })();

    return () => {
      active = false;
    };
  }, []);

  const handleBrowse = async () => {
    setErrorMsg(null);
    try {
      const picked = await invoke<string | null>("pick_install_dir", {
        currentDir: installPath || null,
      });
      if (picked) {
        setInstallPath(picked);
        await refreshDiskSpace(picked);
      }
    } catch (err) {
      setErrorMsg(`Folder picker error: ${String(err)}`);
    }
  };

  const startInstall = async () => {
    if (initializing || checkingDisk || !installPath || !diskEnough || isWorking) return;

    setScreen("installing");
    setIsWorking(true);
    setCancelling(false);
    setErrorMsg(null);
    setCompletionAnnouncement("");
    setProgress(0);
    setStage("prepare");
    setStatusMsg("Checking disk space...");
    setDownloaded(0);
    setTotal(0);
    setSpeedBps(0);

    const unlisten = await listen<ProgressPayload>("install-progress", (event) => {
      const p = event.payload;
      setProgress(p.progress);
      setStatusMsg(p.msg);
      setStage(p.stage);
      if (p.stage === "download") {
        setDownloaded(p.downloaded);
        setTotal(p.total);
        setSpeedBps(p.speed_bps);
      }
    });

    try {
      await invoke("install_app", {
        targetDir: installPath,
        createDesktop,
        createStart,
      });
      setProgress(100);
      setStage("finished");
      setStatusMsg("Armor3D is installed and ready to launch.");
      setCompletionAnnouncement("Armor3D installation complete.");
      setExistingInstall({ install_dir: installPath, version: "0.8.0" });
    } catch (err) {
      setErrorMsg(String(err));
    } finally {
      unlisten();
      setIsWorking(false);
      setCancelling(false);
    }
  };

  const startUninstall = async () => {
    if (isWorking) return;

    setScreen("uninstalling");
    setIsWorking(true);
    setErrorMsg(null);
    setCompletionAnnouncement("");
    setProgress(0);
    setStage("prepare");
    setStatusMsg("Locating installed files...");

    const unlisten = await listen<ProgressPayload>("install-progress", (event) => {
      const p = event.payload;
      setProgress(p.progress);
      setStatusMsg(p.msg);
      setStage(p.stage);
    });

    try {
      await invoke("uninstall_app", { remUserData: removeUserData });
      setProgress(100);
      setStage("finished");
      setStatusMsg("Armor3D has been removed from this PC.");
      setCompletionAnnouncement("Armor3D uninstall complete.");
      setExistingInstall(null);
    } catch (err) {
      setErrorMsg(String(err));
    } finally {
      unlisten();
      setIsWorking(false);
    }
  };

  const handleCancel = async () => {
    setCancelling(true);
    setStatusMsg("Stopping download and cleaning up temporary files...");
    await invoke("cancel_install");
  };

  const handleBack = () => {
    setErrorMsg(null);
    setScreen(launchedAsUninstall ? "uninstall-confirm" : "setup");
    void invoke("clear_taskbar_progress");
  };

  const handleLaunch = async () => {
    try {
      await invoke("launch_installed_app", {
        exePath: `${installPath}\\Armor3D.exe`,
      });
      await appWindow.close();
    } catch (err) {
      setErrorMsg(`Installed, but failed to start Armor3D: ${String(err)}`);
    }
  };

  const activeStages = screen === "uninstalling" ? UNINSTALL_STAGES : INSTALL_STAGES;
  const activeStageIndex = Math.max(
    0,
    activeStages.findIndex((s) => s.id === stage)
  );
  const isIndeterminate =
    screen === "installing" && isWorking && stage === "download" && total === 0 && progress <= 12;
  const progressState = errorMsg ? "error" : progress >= 100 ? "done" : "active";

  const driveLabel = installPath ? getDriveLabel(installPath) : "Drive";
  const freeText =
    checkingDisk || initializing
      ? "Checking..."
      : freeBytes !== null
      ? `${(freeBytes / 1024 ** 3).toFixed(1)} GB`
      : "Unavailable";
  const requiredGB = (requiredBytes / 1024 ** 3).toFixed(1);

  return (
    <div className="w-screen h-screen flex flex-col bg-[#14171c] border border-[#2c333f] text-[#eef2f6] overflow-hidden">
      {/* Slim Native-Style Window Chrome */}
      <header
        data-tauri-drag-region
        className="flex items-center justify-between pl-3.5 pr-1 py-1 bg-[#0f1216] border-b border-[#262c36] shrink-0 select-none"
      >
        <div data-tauri-drag-region className="flex items-center gap-2 min-w-0">
          <img
            src={armor3dIcon}
            alt=""
            aria-hidden="true"
            className="w-4 h-4 rounded-[2px] pointer-events-none shrink-0"
          />
          <span
            data-tauri-drag-region
            className="text-xs font-medium text-[#d5dce6] truncate"
          >
            Armor3D {screen === "uninstall-confirm" || screen === "uninstalling" ? "Uninstaller" : "Setup"}
          </span>
          <span className="text-xs font-mono-tabular text-[#7d8796]">0.8.0</span>
        </div>

        <div className="flex items-center">
          <button
            type="button"
            onClick={() => appWindow.minimize()}
            aria-label="Minimize"
            className="min-w-9 min-h-7 flex items-center justify-center text-[#9ba5b4] hover:text-[#eef2f6] hover:bg-[#1e232c] transition-colors cursor-pointer"
          >
            <Minus aria-hidden="true" className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            disabled={isWorking}
            onClick={() => appWindow.close()}
            aria-label="Close"
            className="min-w-9 min-h-7 flex items-center justify-center text-[#9ba5b4] hover:text-white hover:bg-[#c93c37] disabled:opacity-35 disabled:cursor-not-allowed transition-colors cursor-pointer"
          >
            <Xmark aria-hidden="true" className="w-3.5 h-3.5" />
          </button>
        </div>
      </header>

      {/* Polite live region for operation completion */}
      <div role="status" aria-live="polite" className="sr-only">
        {completionAnnouncement}
      </div>

      {/* Asymmetric Two-Column Desktop Body */}
      <div className="flex-1 flex min-h-0">
        {/* Left Functional Rail: Identity, Handmade CAD Assets, System Spec */}
        <aside className="w-[268px] shrink-0 bg-[#101318] border-r border-[#262c36] p-5 flex flex-col justify-between">
          <div className="space-y-5">
            {/* Brand Lockup */}
            <div className="flex items-center gap-3">
              <img
                src={armor3dIcon}
                alt=""
                aria-hidden="true"
                className="w-11 h-11 rounded-[4px] border border-[#2c333f] shrink-0"
              />
              <div className="min-w-0">
                <p className="font-display text-2xl leading-none tracking-wide text-[#eef2f6]">
                  ARMOR3D
                </p>
                <p className="text-xs text-[#9ba5b4] mt-1">
                  3D CAD · Windows x64
                </p>
              </div>
            </div>

            {/* Real Handmade CAD Tool Strip from Assets/ */}
            <div className="border border-[#262c36] rounded-[4px] overflow-hidden">
              <div className="px-2.5 py-1.5 bg-[#161a21] border-b border-[#262c36] flex items-center justify-between">
                <span className="text-xs font-medium text-[#b9c2cf]">Core Toolset</span>
                <span className="text-xs font-mono-tabular text-[#7d8796]">wgpu + Python</span>
              </div>
              <div className="cad-blueprint-well p-2.5">
                <ul className="grid grid-cols-2 gap-1.5 list-none m-0 p-0">
                  {HANDMADE_TOOLS.map((tool) => (
                    <li
                      key={tool.name}
                      className="flex items-center gap-2 px-2 py-1.5 rounded-[3px] bg-[#101318]/85 border border-[#232934]"
                    >
                      <img
                        src={tool.src}
                        alt=""
                        aria-hidden="true"
                        className="w-4 h-4 object-contain opacity-90 shrink-0"
                      />
                      <span className="text-xs text-[#b9c2cf] leading-tight truncate">
                        {tool.name}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>

            {/* Key/Value Build & System Facts */}
            <dl className="space-y-2.5 text-xs border-t border-[#262c36] pt-4 m-0">
              <div className="flex items-baseline justify-between gap-2">
                <dt className="text-[#7d8796]">Status</dt>
                <dd className="m-0 font-medium text-[#eef2f6] text-right">
                  {initializing
                    ? "Checking..."
                    : existingInstall
                    ? `Installed (v${existingInstall.version})`
                    : "Not installed"}
                </dd>
              </div>
              <div className="flex items-baseline justify-between gap-2">
                <dt className="text-[#7d8796]">Release</dt>
                <dd className="m-0 font-mono-tabular text-[#d5dce6]">v0.8.0 (latest)</dd>
              </div>
              <div className="flex items-baseline justify-between gap-2">
                <dt className="text-[#7d8796]">Required space</dt>
                <dd className="m-0 font-mono-tabular text-[#d5dce6]">{requiredGB} GB min</dd>
              </div>
              <div className="flex items-baseline justify-between gap-2">
                <dt className="text-[#7d8796]">{driveLabel} available</dt>
                <dd
                  className={`m-0 font-mono-tabular font-medium ${
                    !diskEnough && !initializing && !checkingDisk
                      ? "text-[#f06a6a]"
                      : "text-[#d5dce6]"
                  }`}
                >
                  {freeText}
                </dd>
              </div>
            </dl>
          </div>

          <p className="text-xs text-[#7d8796] leading-relaxed border-t border-[#262c36] pt-3 m-0">
            Native Windows 10/11 build. Downloads directly from GitHub Releases.
          </p>
        </aside>

        {/* Right Workspace + Docked Bottom Action Bar */}
        <main className="flex-1 flex flex-col min-w-0 min-h-0 bg-[#14171c]">
          {screen === "setup" ? (
            <>
              <div className="flex-1 overflow-y-auto px-7 py-6 space-y-6">
                <div>
                  <h1 className="heading-tight text-2xl font-semibold text-[#eef2f6] m-0">
                    {existingInstall ? "Update or reinstall Armor3D" : "Install Armor3D"}
                  </h1>
                  <p className="text-sm text-[#9ba5b4] mt-1.5 max-w-[56ch]">
                    {existingInstall
                      ? `Armor3D v${existingInstall.version} was found on this PC. Continuing replaces Armor3D.exe while keeping your saved UI settings.`
                      : "Choose where to place Armor3D.exe and which Windows shortcuts to create."}
                  </p>
                </div>

                {/* Destination Folder */}
                <section className="space-y-2">
                  <div className="flex items-baseline justify-between gap-4">
                    <span className="text-xs font-medium text-[#d5dce6]">
                      Destination folder
                    </span>
                    <span
                      className={`text-xs font-mono-tabular ${
                        !diskEnough && !checkingDisk && !initializing
                          ? "text-[#f06a6a] font-medium"
                          : "text-[#9ba5b4]"
                      }`}
                    >
                      {initializing || checkingDisk
                        ? "Checking available drive space..."
                        : freeBytes !== null
                        ? `${freeText} free on ${driveLabel}`
                        : "Drive space unavailable"}
                    </span>
                  </div>

                  <div className="flex items-stretch gap-2">
                    <div
                      title={installPath}
                      className="flex-1 min-w-0 px-3 py-2 rounded-[4px] bg-[#0c0f13] border border-[#2c333f] text-xs font-mono-tabular text-[#d5dce6] truncate flex items-center"
                    >
                      {initializing ? "Resolving default install directory..." : installPath}
                    </div>
                    <button
                      type="button"
                      disabled={initializing}
                      onClick={handleBrowse}
                      className="min-h-9 px-3.5 py-2 rounded-[4px] bg-[#1e232c] hover:bg-[#262d38] border border-[#394250] text-xs font-medium text-[#eef2f6] disabled:opacity-45 disabled:cursor-not-allowed flex items-center gap-1.5 transition-colors cursor-pointer shrink-0 select-none"
                    >
                      <FolderOpen aria-hidden="true" className="w-4 h-4 text-[#9ba5b4]" />
                      Browse...
                    </button>
                  </div>

                  {!initializing && !checkingDisk && !diskEnough && (
                    <div
                      role="alert"
                      className="flex items-start gap-2 px-3 py-2 rounded-[4px] bg-[#2a1618] border border-[#7a2e34] text-xs text-[#f5b4b4]"
                    >
                      <TriangleExclamation
                        aria-hidden="true"
                        className="w-4 h-4 shrink-0 text-[#f06a6a] mt-0.5"
                      />
                      <span>
                        {diskError ||
                          `At least ${requiredGB} GB of free space is required on ${driveLabel}. Choose another drive or free up space.`}
                      </span>
                    </div>
                  )}
                </section>

                {/* Shortcut Options */}
                <section className="space-y-2">
                  <span className="block text-xs font-medium text-[#d5dce6]">
                    Shortcuts
                  </span>
                  <div className="border border-[#262c36] rounded-[4px] bg-[#101318] divide-y divide-[#262c36]">
                    <div className="flex items-start gap-3 px-3.5 py-2.5 hover:bg-[#171b22] transition-colors">
                      <input
                        id={desktopId}
                        type="checkbox"
                        checked={createDesktop}
                        onChange={(e) => setCreateDesktop(e.target.checked)}
                        className="mt-0.5 w-4 h-4 cursor-pointer shrink-0"
                      />
                      <label htmlFor={desktopId} className="cursor-pointer flex-1">
                        <span className="block text-sm text-[#eef2f6] leading-snug">
                          Create Desktop shortcut
                        </span>
                        <span className="block text-xs text-[#7d8796]">
                          Places Armor3D.lnk on your Desktop
                        </span>
                      </label>
                    </div>

                    <div className="flex items-start gap-3 px-3.5 py-2.5 hover:bg-[#171b22] transition-colors">
                      <input
                        id={startMenuId}
                        type="checkbox"
                        checked={createStart}
                        onChange={(e) => setCreateStart(e.target.checked)}
                        className="mt-0.5 w-4 h-4 cursor-pointer shrink-0"
                      />
                      <label htmlFor={startMenuId} className="cursor-pointer flex-1">
                        <span className="block text-sm text-[#eef2f6] leading-snug">
                          Create Start Menu shortcut
                        </span>
                        <span className="block text-xs text-[#7d8796]">
                          Adds Armor3D to Windows Start Menu search
                        </span>
                      </label>
                    </div>
                  </div>
                </section>

                {errorMsg && (
                  <div
                    role="alert"
                    className="flex items-start gap-2 px-3 py-2.5 rounded-[4px] bg-[#2a1618] border border-[#7a2e34] text-xs text-[#f5b4b4]"
                  >
                    <TriangleExclamation
                      aria-hidden="true"
                      className="w-4 h-4 shrink-0 text-[#f06a6a] mt-0.5"
                    />
                    <span className="break-words">{errorMsg}</span>
                  </div>
                )}
              </div>

              {/* Docked Bottom Action Bar */}
              <footer className="px-7 py-3.5 bg-[#101318] border-t border-[#262c36] flex items-center justify-between gap-4 shrink-0">
                <div>
                  {existingInstall ? (
                    <button
                      type="button"
                      onClick={() => {
                        setErrorMsg(null);
                        setScreen("uninstall-confirm");
                      }}
                      className="min-h-9 px-3.5 py-2 rounded-[4px] bg-[#1e232c] hover:bg-[#2a181a] hover:text-[#f5b4b4] border border-[#394250] hover:border-[#7a2e34] text-xs font-medium text-[#d5dce6] flex items-center gap-1.5 transition-colors cursor-pointer select-none"
                    >
                      <TrashBin aria-hidden="true" className="w-3.5 h-3.5" />
                      Uninstall...
                    </button>
                  ) : (
                    <span className="text-xs text-[#7d8796]">
                      No administrator rights required
                    </span>
                  )}
                </div>

                <div className="flex items-center gap-2.5">
                  <button
                    type="button"
                    onClick={() => appWindow.close()}
                    className="min-h-9 px-4 py-2 rounded-[4px] bg-[#1e232c] hover:bg-[#262d38] border border-[#394250] text-xs font-medium text-[#d5dce6] transition-colors cursor-pointer select-none"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={initializing || checkingDisk || !diskEnough || !installPath}
                    onClick={startInstall}
                    className="min-h-9 px-6 py-2 rounded-[4px] bg-[#2f81f7] hover:bg-[#3d8bfd] active:bg-[#256fd6] disabled:bg-[#232934] disabled:text-[#6e7785] disabled:cursor-not-allowed text-xs font-semibold text-white transition-colors cursor-pointer select-none"
                  >
                    {initializing
                      ? "Loading..."
                      : existingInstall
                      ? "Update Armor3D"
                      : "Install"}
                  </button>
                </div>
              </footer>
            </>
          ) : screen === "uninstall-confirm" ? (
            <>
              <div className="flex-1 overflow-y-auto px-7 py-6 space-y-5">
                <div>
                  <h1 className="heading-tight text-2xl font-semibold text-[#eef2f6] m-0">
                    Uninstall Armor3D
                  </h1>
                  <p className="text-sm text-[#9ba5b4] mt-1.5 max-w-[56ch]">
                    Removes the Armor3D executable, shortcuts, and Windows Apps &amp; Features
                    registration from this PC.
                  </p>
                </div>

                <div className="space-y-1.5">
                  <span className="block text-xs font-medium text-[#d5dce6]">
                    Installed folder
                  </span>
                  <div className="px-3 py-2 rounded-[4px] bg-[#0c0f13] border border-[#2c333f] text-xs font-mono-tabular text-[#d5dce6] truncate">
                    {existingInstall?.install_dir || installPath || "Not found"}
                  </div>
                </div>

                <div className="border border-[#262c36] rounded-[4px] bg-[#101318] px-3.5 py-3 flex items-start gap-3 hover:bg-[#171b22] transition-colors">
                  <input
                    id={removeDataId}
                    type="checkbox"
                    checked={removeUserData}
                    onChange={(e) => setRemoveUserData(e.target.checked)}
                    className="mt-0.5 w-4 h-4 accent-[#d94848] cursor-pointer shrink-0"
                  />
                  <label htmlFor={removeDataId} className="cursor-pointer flex-1">
                    <span className="block text-sm text-[#eef2f6] leading-snug">
                      Delete saved user data and API key
                    </span>
                    <span className="block text-xs text-[#7d8796]">
                      Also removes %APPDATA%\Armor3D (ui_settings.json, chat_memory.json) and .env
                    </span>
                  </label>
                </div>
              </div>

              <footer className="px-7 py-3.5 bg-[#101318] border-t border-[#262c36] flex items-center justify-between gap-4 shrink-0">
                <span className="text-xs text-[#7d8796]">
                  Make sure Armor3D is closed before uninstalling.
                </span>
                <div className="flex items-center gap-2.5">
                  <button
                    type="button"
                    onClick={() => {
                      if (launchedAsUninstall) {
                        void appWindow.close();
                      } else {
                        setScreen("setup");
                      }
                    }}
                    className="min-h-9 px-4 py-2 rounded-[4px] bg-[#1e232c] hover:bg-[#262d38] border border-[#394250] text-xs font-medium text-[#d5dce6] transition-colors cursor-pointer select-none"
                  >
                    {launchedAsUninstall ? "Cancel" : "Back"}
                  </button>
                  <button
                    type="button"
                    onClick={startUninstall}
                    className="min-h-9 px-5 py-2 rounded-[4px] bg-[#c93c37] hover:bg-[#d94848] text-xs font-semibold text-white flex items-center gap-1.5 transition-colors cursor-pointer select-none"
                  >
                    <TrashBin aria-hidden="true" className="w-3.5 h-3.5" />
                    Uninstall Armor3D
                  </button>
                </div>
              </footer>
            </>
          ) : (
            /* Installing / Uninstalling Progress Workspace */
            <>
              <div className="flex-1 overflow-y-auto px-7 py-6 flex flex-col gap-5 min-h-0">
                <div className="flex items-start justify-between gap-4">
                  <div className="min-w-0">
                    <h1
                      id={progressLabelId}
                      className="heading-tight text-2xl font-semibold text-[#eef2f6] m-0"
                    >
                      {errorMsg
                        ? screen === "uninstalling"
                          ? "Uninstall failed"
                          : "Installation failed"
                        : progress >= 100
                        ? screen === "uninstalling"
                          ? "Armor3D uninstalled"
                          : "Armor3D installed"
                        : screen === "uninstalling"
                        ? "Uninstalling Armor3D"
                        : "Installing Armor3D"}
                    </h1>
                    <p className="text-xs font-mono-tabular text-[#7d8796] mt-1 truncate">
                      {installPath}
                    </p>
                  </div>
                  <span className="font-mono-tabular text-xl font-semibold text-[#eef2f6] shrink-0">
                    {isIndeterminate ? "…" : `${Math.round(progress)}%`}
                  </span>
                </div>

                {/* Progress Bar + Real Download Telemetry */}
                <div className="space-y-2">
                  <div className="flex items-baseline justify-between gap-3 text-xs">
                    <span className="text-[#d5dce6] truncate">{statusMsg}</span>
                    <span className="font-mono-tabular text-[#9ba5b4] shrink-0">
                      {screen === "installing" && stage === "download" && total > 0
                        ? `${formatBytes(downloaded)} / ${formatBytes(total)}${
                            speedBps > 0 ? ` · ${formatBytes(speedBps)}/s` : ""
                          }`
                        : isIndeterminate
                        ? "Connecting to GitHub..."
                        : ""}
                    </span>
                  </div>

                  <progress
                    aria-labelledby={progressLabelId}
                    data-state={progressState}
                    max={100}
                    value={isIndeterminate ? undefined : Math.round(progress)}
                    className="installer-progress"
                  />
                </div>

                {errorMsg && (
                  <div
                    role="alert"
                    className="flex items-start gap-2.5 px-3.5 py-2.5 rounded-[4px] bg-[#2a1618] border border-[#7a2e34] text-xs text-[#f5b4b4]"
                  >
                    <TriangleExclamation
                      aria-hidden="true"
                      className="w-4 h-4 shrink-0 text-[#f06a6a] mt-0.5"
                    />
                    <span className="break-words">{errorMsg}</span>
                  </div>
                )}

                {/* Real Task Step Log */}
                <div className="flex-1 min-h-0 flex flex-col border border-[#262c36] rounded-[4px] bg-[#0c0f13] overflow-hidden">
                  <div className="px-3.5 py-1.5 bg-[#101318] border-b border-[#262c36] flex items-center justify-between text-xs text-[#7d8796]">
                    <span>Progress log</span>
                    <span className="font-mono-tabular">
                      Step {Math.min(activeStageIndex + 1, activeStages.length)}/{activeStages.length}
                    </span>
                  </div>
                  <div className="flex-1 overflow-y-auto px-3.5 py-3">
                    <ul className="space-y-2 list-none m-0 p-0">
                      {activeStages.map((item, idx) => {
                        const isDone =
                          progress >= 100 || (!errorMsg && idx < activeStageIndex);
                        const isCurrent =
                          !errorMsg && progress < 100 && idx === activeStageIndex;
                        const isFailed = Boolean(errorMsg) && idx === activeStageIndex;

                        return (
                          <li
                            key={item.id}
                            className={`flex items-center gap-2.5 text-xs ${
                              isDone
                                ? "text-[#d5dce6]"
                                : isCurrent
                                ? "text-[#eef2f6] font-medium"
                                : isFailed
                                ? "text-[#f06a6a] font-medium"
                                : "text-[#656f7e]"
                            }`}
                          >
                            {isDone ? (
                              <Check
                                aria-hidden="true"
                                className="w-3.5 h-3.5 text-[#3fb950] shrink-0"
                              />
                            ) : isFailed ? (
                              <TriangleExclamation
                                aria-hidden="true"
                                className="w-3.5 h-3.5 text-[#f06a6a] shrink-0"
                              />
                            ) : isCurrent ? (
                              <span
                                aria-hidden="true"
                                className="w-3.5 text-center font-mono-tabular font-bold text-[#2f81f7] shrink-0"
                              >
                                &gt;
                              </span>
                            ) : (
                              <span
                                aria-hidden="true"
                                className="w-3.5 text-center font-mono-tabular text-[#4a5464] shrink-0"
                              >
                                ·
                              </span>
                            )}
                            <span className="truncate">{item.label}</span>
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                </div>
              </div>

              {/* Docked Bottom Action Bar */}
              <footer className="px-7 py-3.5 bg-[#101318] border-t border-[#262c36] flex items-center justify-between gap-4 shrink-0">
                <span className="text-xs text-[#7d8796]">
                  {isWorking
                    ? "Progress is also shown on the Windows taskbar icon."
                    : errorMsg
                    ? "No partial files were left in the target folder."
                    : progress >= 100
                    ? "All steps finished."
                    : ""}
                </span>

                <div className="flex items-center gap-2.5">
                  {isWorking && screen === "installing" ? (
                    <button
                      type="button"
                      disabled={cancelling}
                      onClick={handleCancel}
                      className="min-h-9 px-4 py-2 rounded-[4px] bg-[#1e232c] hover:bg-[#2a181a] hover:text-[#f5b4b4] border border-[#394250] hover:border-[#7a2e34] text-xs font-medium text-[#d5dce6] disabled:opacity-45 transition-colors cursor-pointer select-none"
                    >
                      {cancelling ? "Cancelling..." : "Cancel"}
                    </button>
                  ) : errorMsg ? (
                    <>
                      <button
                        type="button"
                        onClick={handleBack}
                        className="min-h-9 px-4 py-2 rounded-[4px] bg-[#1e232c] hover:bg-[#262d38] border border-[#394250] text-xs font-medium text-[#d5dce6] transition-colors cursor-pointer select-none"
                      >
                        Back
                      </button>
                      <button
                        type="button"
                        onClick={screen === "uninstalling" ? startUninstall : startInstall}
                        className="min-h-9 px-5 py-2 rounded-[4px] bg-[#2f81f7] hover:bg-[#3d8bfd] text-xs font-semibold text-white flex items-center gap-1.5 transition-colors cursor-pointer select-none"
                      >
                        <ArrowRotateLeft aria-hidden="true" className="w-3.5 h-3.5" />
                        Retry
                      </button>
                    </>
                  ) : progress >= 100 && screen === "installing" ? (
                    <>
                      <button
                        type="button"
                        onClick={() => appWindow.close()}
                        className="min-h-9 px-4 py-2 rounded-[4px] bg-[#1e232c] hover:bg-[#262d38] border border-[#394250] text-xs font-medium text-[#d5dce6] transition-colors cursor-pointer select-none"
                      >
                        Close
                      </button>
                      <button
                        type="button"
                        onClick={handleLaunch}
                        className="min-h-9 px-6 py-2 rounded-[4px] bg-[#2f81f7] hover:bg-[#3d8bfd] text-xs font-semibold text-white transition-colors cursor-pointer select-none"
                      >
                        Launch Armor3D
                      </button>
                    </>
                  ) : progress >= 100 && screen === "uninstalling" ? (
                    <button
                      type="button"
                      onClick={() => appWindow.close()}
                      className="min-h-9 px-5 py-2 rounded-[4px] bg-[#1e232c] hover:bg-[#262d38] border border-[#394250] text-xs font-semibold text-[#eef2f6] transition-colors cursor-pointer select-none"
                    >
                      Close
                    </button>
                  ) : null}
                </div>
              </footer>
            </>
          )}
        </main>
      </div>
    </div>
  );
}

export default App;
