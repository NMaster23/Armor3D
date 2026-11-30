import { useEffect, useId, useState } from "react";
import "./App.css";
import { Card, ProgressBar, ScrollShadow, Typography } from "@heroui/react";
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

type Screen = "welcome" | "installing" | "uninstalling";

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
  { id: "prepare", label: "Checking disk space & preparing folder" },
  { id: "download", label: "Downloading Armor3D from GitHub Releases" },
  { id: "install", label: "Finalizing Armor3D executable" },
  { id: "config", label: "Writing default configuration" },
  { id: "register", label: "Registering with Windows Apps & Features" },
  { id: "shortcuts", label: "Creating shortcuts" },
  { id: "finished", label: "Installation complete" },
];

const UNINSTALL_STAGES = [
  { id: "prepare", label: "Locating Armor3D installation" },
  { id: "remove", label: "Removing Armor3D executable" },
  { id: "shortcuts", label: "Removing shortcuts" },
  { id: "register", label: "Removing Windows registration" },
  { id: "config", label: "Cleaning up configuration" },
  { id: "cleanup", label: "Finalizing cleanup" },
  { id: "finished", label: "Uninstall complete" },
];

const FLAVOR_LINES = [
  "Reticulating splines (mandatory by municipal code)",
  "Polishing the toolbar with a microfiber cloth",
  "Asking the high council for .3dm support",
  "Negotiating an uneasy truce with your antivirus",
  "Unstrangling stray TCP packets that arrived out of order",
  "Warming up the wgpu rendering pipeline",
];

function formatBytes(bytes: number): string {
  if (bytes <= 0) return "0 MB";
  const mb = bytes / (1024 * 1024);
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
  return `${mb.toFixed(1)} MB`;
}

function App() {
  const desktopId = useId();
  const startMenuId = useId();
  const removeDataId = useId();

  const [screen, setScreen] = useState<Screen>("welcome");
  const [launchMode, setLaunchMode] = useState<"install" | "uninstall">("install");
  const [existingInstall, setExistingInstall] = useState<InstallStatus | null>(null);
  const [isLoaded, setIsLoaded] = useState(false);

  const fullText = "The Next Generation of CAD";
  const [displayText, setDisplayText] = useState("");
  const [isReady, setIsReady] = useState(false);

  const [installPath, setInstallPath] = useState("");
  const [freeGB, setFreeGB] = useState<number | null>(null);
  const [diskEnough, setDiskEnough] = useState(true);
  const [createDesktop, setCreateDesktop] = useState(true);
  const [createStart, setCreateStart] = useState(true);
  const [removeUserData, setRemoveUserData] = useState(false);

  const [progress, setProgress] = useState(0);
  const [statusMsg, setStatusMsg] = useState("Preparing...");
  const [stage, setStage] = useState("prepare");
  const [downloaded, setDownloaded] = useState(0);
  const [total, setTotal] = useState(0);
  const [speedBps, setSpeedBps] = useState(0);
  const [flavorText, setFlavorText] = useState(FLAVOR_LINES[0]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [completionAnnouncement, setCompletionAnnouncement] = useState("");
  const [isWorking, setIsWorking] = useState(false);
  const [cancelling, setCancelling] = useState(false);

  const appWindow = getCurrentWebviewWindow();

  const refreshDiskSpace = async (path: string) => {
    try {
      const info = await invoke<DiskSpaceInfo>("check_disk_space", {
        targetPath: path,
      });
      setFreeGB(Math.round((info.free / 1024 ** 3) * 10) / 10);
      setDiskEnough(info.enough);
    } catch {
      setFreeGB(null);
      setDiskEnough(false);
    }
  };

  useEffect(() => {
    const timer = setTimeout(() => setIsLoaded(true), 50);

    (async () => {
      try {
        const [mode, status, paths] = await Promise.all([
          invoke<string>("get_launch_mode"),
          invoke<InstallStatus | null>("get_install_status"),
          invoke<InstallPaths>("get_default_paths"),
        ]);

        if (mode === "uninstall") {
          setLaunchMode("uninstall");
        }
        setExistingInstall(status);

        const initialPath = status?.install_dir || paths.default_dir;
        setInstallPath(initialPath);
        await refreshDiskSpace(initialPath);
      } catch (err) {
        setErrorMsg(`Initialization error: ${String(err)}`);
      }
    })();

    return () => clearTimeout(timer);
  }, []);

  useEffect(() => {
    let index = 0;
    const interval = setInterval(() => {
      index++;
      setDisplayText(fullText.slice(0, index));
      if (index >= fullText.length) {
        clearInterval(interval);
        setTimeout(() => setIsReady(true), 200);
      }
    }, 35);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    if (screen !== "installing" || !isWorking || errorMsg) return;
    let idx = 0;
    const timer = setInterval(() => {
      idx = (idx + 1) % FLAVOR_LINES.length;
      setFlavorText(FLAVOR_LINES[idx]);
    }, 2500);
    return () => clearInterval(timer);
  }, [screen, isWorking, errorMsg]);

  const handleBrowse = async () => {
    try {
      const picked = await invoke<string | null>("pick_install_dir", {
        currentDir: installPath || null,
      });
      if (picked) {
        setInstallPath(picked);
        await refreshDiskSpace(picked);
      }
    } catch (err) {
      setErrorMsg(`Could not open folder picker: ${String(err)}`);
    }
  };

  const startInstall = async () => {
    if (!installPath || !diskEnough || isWorking) return;

    setScreen("installing");
    setIsWorking(true);
    setCancelling(false);
    setErrorMsg(null);
    setCompletionAnnouncement("");
    setProgress(0);
    setStage("prepare");
    setStatusMsg("Preparing installation...");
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
      setStatusMsg("Installation Complete");
      setCompletionAnnouncement("Armor3D installation complete.");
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
    setStatusMsg("Starting uninstall...");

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
      setStatusMsg("Armor3D has been uninstalled");
      setCompletionAnnouncement("Armor3D has been uninstalled.");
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
    setStatusMsg("Cancelling installation...");
    await invoke("cancel_install");
  };

  const handleLaunch = async () => {
    try {
      await invoke("launch_installed_app", {
        exePath: `${installPath}\\Armor3D.exe`,
      });
      await appWindow.close();
    } catch (err) {
      setErrorMsg(`Installed, but failed to launch Armor3D: ${String(err)}`);
    }
  };

  const activeStages = screen === "uninstalling" ? UNINSTALL_STAGES : INSTALL_STAGES;
  const activeStageIndex = Math.max(
    0,
    activeStages.findIndex((s) => s.id === stage)
  );

  return (
    <div
      className={`dark w-screen h-screen flex flex-col bg-[#121217]/85 border border-white/10 rounded-xl overflow-hidden text-white transition-opacity duration-500 ${
        isLoaded ? "opacity-100" : "opacity-0"
      }`}
    >
      {/* Draggable Title Bar */}
      <header
        data-tauri-drag-region
        className="flex items-center justify-between px-5 py-3 border-b border-white/10 bg-black/20 shrink-0 select-none"
      >
        <div data-tauri-drag-region className="flex items-center gap-2.5">
          <span
            aria-hidden="true"
            className="w-2.5 h-2.5 rounded-full bg-blue-500 shadow-sm shadow-blue-400"
          />
          <span
            data-tauri-drag-region
            className="text-sm font-semibold tracking-wide text-zinc-200"
          >
            Armor3D {launchMode === "uninstall" ? "Uninstaller" : "Installer"}
          </span>
          <span className="text-xs font-mono text-zinc-400">v0.8.0</span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => appWindow.minimize()}
            aria-label="Minimize"
            className="min-w-7 min-h-7 flex items-center justify-center rounded-lg text-zinc-400 hover:text-white hover:bg-white/10 transition-colors cursor-pointer"
          >
            <Minus aria-hidden="true" className="w-4 h-4" />
          </button>
          <button
            type="button"
            disabled={isWorking}
            onClick={() => appWindow.close()}
            aria-label="Close"
            className="min-w-7 min-h-7 flex items-center justify-center rounded-lg text-zinc-400 hover:text-white hover:bg-red-500/80 disabled:opacity-40 disabled:cursor-not-allowed transition-colors cursor-pointer"
          >
            <Xmark aria-hidden="true" className="w-4 h-4" />
          </button>
        </div>
      </header>

      {/* Polite status announcer for completion */}
      <div role="status" aria-live="polite" className="sr-only">
        {completionAnnouncement}
      </div>

      {/* Main Content */}
      <main className="flex-1 flex items-center justify-center p-8 overflow-hidden">
        {screen === "welcome" && launchMode === "uninstall" ? (
          <div className="w-full max-w-[580px] flex flex-col items-center text-center gap-6">
            <div className="w-14 h-14 rounded-2xl bg-red-500/15 border border-red-500/30 flex items-center justify-center">
              <TrashBin aria-hidden="true" className="w-7 h-7 text-red-400" />
            </div>
            <div>
              <h1 className="text-3xl font-bold text-white">Uninstall Armor3D</h1>
              <p className="text-sm text-zinc-300 mt-2">
                This will remove Armor3D and its shortcuts from:
              </p>
              <p className="text-xs font-mono text-zinc-200 bg-zinc-900/80 border border-white/10 rounded-lg px-3 py-2 mt-3 truncate">
                {existingInstall?.install_dir || installPath}
              </p>
            </div>

            <div className="flex items-center gap-2.5 text-sm text-zinc-200">
              <input
                id={removeDataId}
                type="checkbox"
                checked={removeUserData}
                onChange={(e) => setRemoveUserData(e.target.checked)}
                className="rounded w-4 h-4 accent-red-500 cursor-pointer"
              />
              <label htmlFor={removeDataId} className="cursor-pointer">
                Also delete saved UI settings, API key (.env), and AI chat history
              </label>
            </div>

            <div className="flex items-center gap-3 w-full max-w-[360px] mt-2">
              <button
                type="button"
                onClick={() => appWindow.close()}
                className="flex-1 min-h-10 py-2.5 rounded-xl bg-zinc-800 hover:bg-zinc-700 text-zinc-100 font-medium transition-colors cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={startUninstall}
                className="flex-1 min-h-10 py-2.5 rounded-xl bg-red-600 hover:bg-red-500 text-white font-semibold shadow-lg shadow-red-600/20 transition-colors cursor-pointer"
              >
                Uninstall
              </button>
            </div>
          </div>
        ) : screen === "welcome" ? (
          <div className="w-full max-w-[740px] flex flex-col items-center">
            <h1 className="text-center text-5xl font-bold leading-tight bg-gradient-to-r from-white via-blue-200 to-zinc-400 bg-clip-text text-transparent min-h-[4rem]">
              {displayText}
              {!isReady && (
                <span
                  aria-hidden="true"
                  className="inline-block w-[6px] h-[0.85em] bg-blue-400 ml-2 align-middle rounded-sm animate-pulse"
                />
              )}
            </h1>

            {existingInstall && (
              <div className="mt-4 px-4 py-2 rounded-xl bg-blue-500/10 border border-blue-500/30 text-xs text-blue-200">
                Armor3D <span className="font-mono font-semibold">v{existingInstall.version}</span>{" "}
                is already installed. Continuing will update or reinstall it.
              </div>
            )}

            {/* Install Directory Row */}
            <div className="w-full max-w-[580px] mt-7">
              <div className="flex items-center justify-between text-xs text-zinc-300 mb-1.5 px-1">
                <span>Install location</span>
                <span
                  className={
                    diskEnough
                      ? "text-zinc-300 font-mono"
                      : "text-red-400 font-mono font-semibold"
                  }
                >
                  {freeGB !== null ? `${freeGB} GB free` : "Checking disk..."}
                  {!diskEnough && " (1 GB required)"}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <div className="flex-1 text-xs font-mono text-zinc-200 bg-zinc-900/90 border border-white/10 px-3.5 py-2.5 rounded-xl truncate">
                  {installPath || "Loading default path..."}
                </div>
                <button
                  type="button"
                  onClick={handleBrowse}
                  className="min-h-9 flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-zinc-800 hover:bg-zinc-700 border border-white/10 text-xs font-medium text-zinc-100 transition-colors cursor-pointer shrink-0 select-none"
                >
                  <FolderOpen aria-hidden="true" className="w-4 h-4" />
                  Browse
                </button>
              </div>
            </div>

            {/* Shortcut Checkboxes */}
            <div className="flex items-center gap-6 mt-5">
              <div className="flex items-center gap-2 text-xs text-zinc-200">
                <input
                  id={desktopId}
                  type="checkbox"
                  checked={createDesktop}
                  onChange={(e) => setCreateDesktop(e.target.checked)}
                  className="rounded w-4 h-4 cursor-pointer"
                />
                <label htmlFor={desktopId} className="cursor-pointer">
                  Create Desktop Shortcut
                </label>
              </div>
              <div className="flex items-center gap-2 text-xs text-zinc-200">
                <input
                  id={startMenuId}
                  type="checkbox"
                  checked={createStart}
                  onChange={(e) => setCreateStart(e.target.checked)}
                  className="rounded w-4 h-4 cursor-pointer"
                />
                <label htmlFor={startMenuId} className="cursor-pointer">
                  Create Start Menu Shortcut
                </label>
              </div>
            </div>

            {errorMsg && (
              <div
                role="alert"
                className="mt-4 flex items-center gap-2 text-xs text-red-200 bg-red-500/15 border border-red-500/35 px-3.5 py-2 rounded-lg"
              >
                <TriangleExclamation aria-hidden="true" className="w-4 h-4 shrink-0 text-red-400" />
                <span>{errorMsg}</span>
              </div>
            )}

            {/* Primary Actions */}
            <div className="flex items-center gap-4 mt-8">
              <button
                type="button"
                disabled={!isReady || !diskEnough || !installPath}
                onClick={startInstall}
                className={`transition-all duration-500 flex items-center justify-center px-8 h-[48px] rounded-full font-medium tracking-wide select-none ${
                  isReady && diskEnough
                    ? "bg-blue-500 hover:bg-blue-400 hover:scale-105 active:scale-95 text-white shadow-xl shadow-blue-500/30 cursor-pointer opacity-100"
                    : "bg-zinc-700 text-zinc-400 cursor-not-allowed opacity-60"
                }`}
              >
                {existingInstall ? "Update / Reinstall" : "Install Armor3D"} &rarr;
              </button>

              {existingInstall && (
                <button
                  type="button"
                  onClick={() => setLaunchMode("uninstall")}
                  className="flex items-center gap-1.5 px-5 h-[48px] rounded-full bg-zinc-800/80 hover:bg-red-500/20 hover:text-red-300 border border-white/10 text-sm text-zinc-200 transition-colors cursor-pointer select-none"
                >
                  <TrashBin aria-hidden="true" className="w-4 h-4" />
                  Uninstall
                </button>
              )}
            </div>
          </div>
        ) : (
          /* Installing / Uninstalling Progress Card */
          <div className="w-full max-w-[780px] bg-[#16161a] border border-[#2a2a32] rounded-2xl shadow-2xl p-7 text-white flex flex-col gap-5">
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0">
                <Typography type="h1" className="text-2xl font-semibold truncate">
                  {errorMsg
                    ? "Operation Failed"
                    : progress >= 100
                    ? statusMsg
                    : screen === "uninstalling"
                    ? "Uninstalling Armor3D..."
                    : "Installing Armor3D..."}
                </Typography>
                {errorMsg ? (
                  <p role="alert" className="text-xs text-red-300 mt-1">
                    {errorMsg}
                  </p>
                ) : (
                  <p className="text-xs text-zinc-300 mt-1 truncate">
                    {screen === "installing" && isWorking ? flavorText : statusMsg}
                  </p>
                )}
              </div>
              {screen === "installing" && isWorking && (
                <button
                  type="button"
                  disabled={cancelling}
                  onClick={handleCancel}
                  className="min-h-8 px-3.5 py-1.5 rounded-lg bg-zinc-800 hover:bg-red-500/20 hover:text-red-300 border border-white/10 text-xs font-medium text-zinc-200 disabled:opacity-50 transition-colors cursor-pointer shrink-0 select-none"
                >
                  {cancelling ? "Cancelling..." : "Cancel"}
                </button>
              )}
            </div>

            <div className="w-full">
              <ProgressBar
                aria-label={screen === "uninstalling" ? "Uninstall progress" : "Installation progress"}
                value={Math.round(progress)}
                className="w-full"
              >
                <div className="flex justify-between items-center mb-2 text-xs text-zinc-300">
                  <span>{statusMsg}</span>
                  <div className="flex items-center gap-3 font-mono">
                    {stage === "download" && total > 0 && (
                      <span className="text-zinc-200">
                        {formatBytes(downloaded)} / {formatBytes(total)}
                        {speedBps > 0 ? ` • ${formatBytes(speedBps)}/s` : ""}
                      </span>
                    )}
                    <ProgressBar.Output className="text-cyan-400 font-medium" />
                  </div>
                </div>
                <ProgressBar.Track className="h-3 w-full bg-zinc-800 rounded-full overflow-hidden">
                  <ProgressBar.Fill
                    className={`h-full rounded-full transition-all duration-150 ${
                      errorMsg
                        ? "bg-red-500"
                        : "bg-gradient-to-r from-blue-500 to-cyan-400"
                    }`}
                  />
                </ProgressBar.Track>
              </ProgressBar>
            </div>

            <Card className="w-full p-0 bg-zinc-900/60 border border-white/5">
              <ScrollShadow className="max-h-[210px] p-4" orientation="vertical">
                <ul className="space-y-2.5 list-none m-0 p-0">
                  {activeStages.map((item, idx) => {
                    const isDone =
                      progress >= 100 || (!errorMsg && idx < activeStageIndex);
                    const isCurrent =
                      !errorMsg && progress < 100 && idx === activeStageIndex;
                    const isFailed = Boolean(errorMsg) && idx === activeStageIndex;

                    return (
                      <li
                        key={item.id}
                        className={`flex items-center gap-3 text-sm ${
                          isDone
                            ? "text-zinc-100"
                            : isCurrent
                            ? "text-cyan-300 font-medium"
                            : isFailed
                            ? "text-red-400 font-medium"
                            : "text-zinc-400"
                        }`}
                      >
                        {isDone ? (
                          <Check aria-hidden="true" className="w-4 h-4 text-green-400 shrink-0" />
                        ) : isFailed ? (
                          <TriangleExclamation
                            aria-hidden="true"
                            className="w-4 h-4 text-red-400 shrink-0"
                          />
                        ) : isCurrent ? (
                          <span
                            aria-hidden="true"
                            className="w-4 text-center text-cyan-400 animate-pulse font-bold shrink-0"
                          >
                            &gt;
                          </span>
                        ) : (
                          <span aria-hidden="true" className="w-4 text-center text-zinc-500 shrink-0">
                            •
                          </span>
                        )}
                        <span className="truncate">{item.label}</span>
                      </li>
                    );
                  })}
                </ul>
              </ScrollShadow>
            </Card>

            {/* Footer Action Buttons */}
            {errorMsg ? (
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => {
                    setErrorMsg(null);
                    setScreen("welcome");
                  }}
                  className="px-5 py-2.5 rounded-xl bg-zinc-800 hover:bg-zinc-700 text-sm text-zinc-100 font-medium transition-colors cursor-pointer select-none"
                >
                  Back
                </button>
                <button
                  type="button"
                  onClick={screen === "uninstalling" ? startUninstall : startInstall}
                  className="flex-1 flex items-center justify-center gap-2 py-2.5 rounded-xl bg-blue-500 hover:bg-blue-400 text-sm text-white font-semibold transition-colors cursor-pointer select-none"
                >
                  <ArrowRotateLeft aria-hidden="true" className="w-4 h-4" />
                  Retry
                </button>
              </div>
            ) : progress >= 100 && screen === "installing" ? (
              <div className="flex items-center gap-3">
                <button
                  type="button"
                  onClick={() => appWindow.close()}
                  className="px-5 py-3 rounded-xl bg-zinc-800 hover:bg-zinc-700 text-sm text-zinc-100 font-medium transition-colors cursor-pointer select-none"
                >
                  Close
                </button>
                <button
                  type="button"
                  onClick={handleLaunch}
                  className="flex-1 py-3 bg-blue-500 hover:bg-blue-400 text-white font-semibold rounded-xl shadow-lg shadow-blue-500/20 cursor-pointer transition-colors select-none"
                >
                  Launch Armor3D &rarr;
                </button>
              </div>
            ) : progress >= 100 && screen === "uninstalling" ? (
              <button
                type="button"
                onClick={() => appWindow.close()}
                className="w-full py-3 bg-zinc-800 hover:bg-zinc-700 text-white font-semibold rounded-xl cursor-pointer transition-colors select-none"
              >
                Close
              </button>
            ) : null}
          </div>
        )}
      </main>
    </div>
  );
}

export default App;
