import { useEffect, useId, useState, useRef } from "react";
import "./App.css";
import { invoke } from "@tauri-apps/api/core";
import {
    ArrowLeft,
    ArrowRight,
    FolderOpen,
    Gear,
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
import { Button, Checkbox, Chip, Dropdown, Input, Label, Link, ProgressBar, TextField, Typography } from "@heroui/react";
import { exit } from "@tauri-apps/api/app";
import { openUrl } from "@tauri-apps/plugin-opener";

type Screen = "setup" | "uninstall-confirm" | "installing" | "uninstalling" | "configuring" | "finished-install" | "finished-uninstall";

interface LogEntry {
  ts: string,
  level: string,
  line: string,
}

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
  const [defaultUnits, setDefaultUnits] = useState("mm");
  const [progress, setProgress] = useState(0);
  const [statusMsg, setStatusMsg] = useState("Waiting to start");
  const [stage, setStage] = useState("prepare");
  const [downloaded, setDownloaded] = useState(0);
  const [logs, setLogs] = useState<LogEntry[]>([]);
  const logEndRef = useRef<HTMLDivElement>(null);
  const pushLog = (level: string, line: string) => {
    const ts = new Date().toLocaleTimeString("en-US", { hour12: false });
    setLogs((prev) => [...prev, { ts, level, line }]);
  };
  useEffect(() => {
    logEndRef.current?.scrollIntoView({ behavior: "smooth"});
  }, [logs])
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
    setLogs([]);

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
    const unListenLog = await listen<{ level: string, line: string }>("install-log", (event) => {
      pushLog(event.payload.level, event.payload.line);
    });
    try {
      await invoke("install_app", {
        targetDir: installPath,
        createDesktop,
        createStart,
        defaultUnits,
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
      unListenLog();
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
    setLogs([]);
    const unlisten = await listen<ProgressPayload>("install-progress", (event) => {
      const p = event.payload;
      setProgress(p.progress);
      setStatusMsg(p.msg);
      setStage(p.stage);
    });
    const unListenLog = await listen<{ level: string, line: string }>("install-log", (event) => {
      pushLog(event.payload.level, event.payload.line);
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
      unListenLog();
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
  const terminalBox = (
    <>
      <div className="bg-[var(--surface-well)] border border-[var(--border-subtle)] rounded-lg my-3 w-full overflow-hidden">
        <div className="px-3 py-1.5 border-b border-[var(--border-subtle)] flex justify-between text-xs text-[var(--text-muted)]">
          <span>Terminal Output</span>
          {screen === "installing" && stage === "download" && total > 0 && (
            <span className="font-mono">
              {downloaded} / {total} bytes ({formatBytes(speedBps)}/s)
            </span>
          )}
        </div>
        <div role="log" className="h-44 overflow-y-auto p-3 font-mono text-xs space-y-1">
          {logs.map((entry, idx) => (
            <div
              key={idx}
              className={
                entry.level === "err"
                  ? "text-[#f06a6a]"
                  : entry.level === "ok"
                  ? "text-[#3fb950]"
                  : entry.level === "download"
                  ? "text-[#58a6ff]"
                  : "text-[#d5dce6]" 
              }
            >
              <span className="text-[#7d8796] mr-2">[{entry.ts}]</span>
              <span className="mr-1.5">[{entry.level.toUpperCase()}]</span>
              <span>{entry.line}</span>
            </div>
          ))}
          <div ref={logEndRef} />
        </div>
      </div>
      <div className="flex gap-3 mt-2">
        {isWorking && screen === "installing" && (
          <Button variant="danger" isDisabled={cancelling} onPress={handleCancel}>
            {cancelling ? "Cancelling..." : "Cancel"}
          </Button>
        )}
        {errorMsg && (
          <>
            <Button variant="secondary" onPress={handleBack}>Back</Button>
            <Button onPress={screen === "uninstalling" ? startUninstall : startInstall}>Retry</Button>
          </>
        )}
      </div>
    </>
  )
  return (
    <>
      {screen === "setup" && (
        <>
          <div className="flex flex-col items-center justifyt-center gap-5 h-screen">
            <img src={armor3dIcon} className="w-16 h-16 rounded-lg" />
            <Button isDisabled={initializing || !diskEnough} onPress={startInstall}>
              {existingInstall ? "Update Armor3D" : "Install Armor3D"} <ArrowRight />
            </Button>
            {!initializing && !diskEnough && (
              <Typography type="body-xs" className="text-[#f06a6a]">
                Not enough disk space on {driveLabel} ({freeText} free)
              </Typography>
            )}
          </div>
          <div className="fixed top-2 left-2 p-4">
            <Button isIconOnly variant="tertiary" onClick={() => exit(0)}>
              <Xmark />
            </Button>
          </div>
          <div className="fixed bottom-2 left-2 p-4">
            <Button isIconOnly variant="secondary" onClick={() => setScreen("configuring")}>
              <Gear />
            </Button>
          </div>
          <div className="fixed bottom-2 right-2 p-4">
            <Button isIconOnly variant="danger" onPress={() => setScreen("uninstall-confirm")}>
              <TrashBin />
            </Button>
          </div>
        </>
      )}
      {screen === "configuring" && (
        <>
          <Button className="fixed top-2 left-2 p-4" variant="tertiary" onPress={() => setScreen("setup")}>
            <ArrowLeft />
          </Button>
          <Typography type="h1" align="center" className="my-3">Settings</Typography>
          <div className="flex space-x-5 w-full justify-start">
            <Button isIconOnly className="left-2 top-3" onPress={handleBrowse}>
              <FolderOpen />
            </Button>
            <TextField value={installPath} isReadOnly>
              <Label>Installation Path</Label>
              <Input />
            </TextField>
          </div>
          {!diskEnough && (
            <TriangleExclamation color="red" />
          )}
          <Typography type="body-xs" className="px-15">{freeText} free on {driveLabel}</Typography>
          <div className="px-2 py-2 flex flex-col gap-4">
              <div className="px-3">
              <Checkbox id="desk-shortcut" isSelected={createDesktop} onChange={setCreateDesktop}>
                <Checkbox.Content>
                  <Checkbox.Control>
                    <Checkbox.Indicator />
                  </Checkbox.Control>
                  <Label>
                    Desktop Shortcut
                  </Label>
                </Checkbox.Content>
              </Checkbox>
              <Checkbox id="start-shortcut" isSelected={createStart} onChange={setCreateStart}>
                <Checkbox.Content>
                  <Checkbox.Control>
                    <Checkbox.Indicator />
                  </Checkbox.Control>
                  <Label>
                    Start Menu Shortcut
                  </Label>
                </Checkbox.Content>
              </Checkbox>
            </div>
            <Dropdown>
              <Button>
                Units: {defaultUnits}
              </Button>
              <Dropdown.Popover>
                <Dropdown.Menu selectionMode="single" selectedKeys={new Set([defaultUnits])} onAction={(key) => setDefaultUnits(String(key))}>
                  <Dropdown.Item id="mm" textValue="mm">
                    <Label>Millimeters (mm)</Label>
                  </Dropdown.Item>
                  <Dropdown.Item id="cm" textValue="cm">
                    <Label>Centimeters (cm)</Label>
                  </Dropdown.Item>
                  <Dropdown.Item id="m" textValue="m">
                    <Label>Meters (m)</Label>
                  </Dropdown.Item>
                  <Dropdown.Item id="in" textValue="in">
                    <Label>Inches (in)</Label>
                  </Dropdown.Item>
                  <Dropdown.Item id="ft" textValue="ft">
                    <Label>Feet (ft)</Label>
                  </Dropdown.Item>
                </Dropdown.Menu>
              </Dropdown.Popover>
            </Dropdown>
          </div>
        </>
      )}
      {screen === "installing" && (
        <>
          <Typography type="h1" align="center" className="my-3">Armor3D Installing...</Typography>
          {progress === 100 && (
            <div className="fixed top-2 right-2 p-4">
              <Button isIconOnly variant="tertiary" onClick={() => setScreen("finished-install")}>
                <ArrowRight />
              </Button>
            </div>
          )}
          <div className="flex flex-col items-center justify-center my-20 mx-5">
              <ProgressBar value={progress}>
                <Label>{statusMsg}</Label>
                <ProgressBar.Output />
                <ProgressBar.Track>
                  <ProgressBar.Fill className={
                      progress === 100
                      ? "bg-success"
                      : "bg-accent"
                  }/>
                </ProgressBar.Track>
              </ProgressBar> 
              {terminalBox}
          </div>
        </>
      )}
      {screen === "uninstalling" && (
        <>
          <Typography type="h1" align="center" className="my-3">Armor3D</Typography>
          {progress === 100 && (
            <div className="fixed top-2 right-2 p-4">
              <Button isIconOnly variant="tertiary" onClick={() => setScreen("finished-uninstall")}>
                <ArrowRight />
              </Button>
            </div>
          )}
          <div className="flex flex-col items-center justify-center my-20 mx-5">
              <ProgressBar value={progress}>
                <Label>{statusMsg}</Label>
                <ProgressBar.Output />
                <ProgressBar.Track>
                  <ProgressBar.Fill className={
                      progress === 100
                      ? "bg-success"
                      : "bg-danger"
                  }/>
                </ProgressBar.Track>
              </ProgressBar>
              {terminalBox}
          </div>
        </>
      )}
      {screen === "finished-install" && (
        <div className="flex flex-col items-center justify-center gap-5 h-screen">
          <Chip color="success">
            Finished Install
          </Chip>
          <Typography type="body-xs" className="text-[#9ba5b4] font-mono">{installPath}</Typography>
          <div className="flex gap-3">
            <Button variant="secondary" onPress={() => exit(0)}>Close</Button>
            <Button onPress={handleLaunch}>
              Launch Armor3D <ArrowRight />
            </Button>
          </div>
        </div>
      )}
      {screen === "finished-uninstall" && (
        <div className="flex flex-col items-center justify-center gap-5 h-screen">
          <Typography type="h1" align="center">Successfully Uninstalled</Typography>
          <Link onPress={() => openUrl("https://github.com/NMaster23/Armor3D/issues")}>
            Report an issue <Link.Icon />
          </Link>
          <Button variant="secondary" onPress={() => exit(0)}>Close</Button>
        </div>
      )}
      {screen === "uninstall-confirm" && (
        <div className="flex flex-col items-center justify-center gap-5 h-screen px-8">
          <Typography type="h1" align="center">Uninstall Armor3D</Typography>
          <Typography type="body-xs" className="text-[#9ba5b4] font-mono">
            {existingInstall?.install_dir || installPath}
          </Typography>
          <Checkbox id="remove-data" isSelected={removeUserData} onChange={setRemoveUserData}>
            <Checkbox.Content>
              <Checkbox.Control>
                <Checkbox.Indicator />
              </Checkbox.Control>
              <Label>Delete saved settings &amp; API key</Label>
            </Checkbox.Content>
          </Checkbox>
          <div className="flex gap-3 mt-2">
            <Button variant="secondary" onPress={() => (launchedAsUninstall ? exit(0) : setScreen("setup"))}>
              {launchedAsUninstall ? "Cancel" : "Back"}
            </Button>
            <Button variant="danger" onPress={startUninstall}>
              <TrashBin /> Uninstall
            </Button>
          </div>
        </div>
      )}
    </>
  );
}

export default App;
