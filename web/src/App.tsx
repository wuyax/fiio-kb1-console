import * as React from "react";
import {
  QueryClient,
  QueryClientProvider,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { Keyboard, Lightbulb, Settings2 } from "lucide-react";
import { Toaster, toast } from "sonner";
import { ActionEditor } from "@/components/keymap/ActionEditor";
import { Kb1Deck } from "@/components/keymap/Kb1Deck";
import { LayerBar } from "@/components/keymap/LayerBar";
import { Topbar } from "@/components/layout/Topbar";
import { UnsavedChangesBar } from "@/components/layout/UnsavedChangesBar";
import { LedRulesPanel } from "@/components/led/LedRulesPanel";
import { SettingsDiagnosticsPanel } from "@/components/settings/SettingsDiagnosticsPanel";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { TooltipProvider } from "@/components/ui/tooltip";
import { useEventStream } from "@/hooks/useEventStream";
import { useTheme } from "@/hooks/useTheme";
import { api } from "@/lib/api";
import { validateKeymapDraft } from "@/lib/validation";
import { useWorkbenchStore, type WorkbenchTab } from "@/store/workbenchStore";
import type { ActionStep, HotSettingsPatch, LayerId } from "@/types/api";

export function WorkbenchShell() {
  const queryClient = useQueryClient();
  const streamStatus = useEventStream();
  const { preference, setPreference, systemDark } = useTheme();
  const [forceShowKeymapErrors, setForceShowKeymapErrors] = React.useState(false);
  const [testingStepKey, setTestingStepKey] = React.useState<string | null>(null);
  const lastSyncedFnRef = React.useRef<number | undefined>(undefined);

  const {
    activeTab,
    keymapDraft,
    dirty,
    selectedProfile,
    selectedControlId,
    selectedTrigger,
    livePressedControls,
    setActiveTab,
    setSelectedProfile,
    setSelectedControlId,
    hydrateKeymap,
    markSaved,
    discardDraft,
  } = useWorkbenchStore();

  const layoutQuery = useQuery({
    queryKey: ["layout"],
    queryFn: api.getLayout,
  });

  const actionsQuery = useQuery({
    queryKey: ["actions"],
    queryFn: api.getActions,
  });

  const keymapQuery = useQuery({
    queryKey: ["keymap"],
    queryFn: api.getKeymap,
  });

  const stateQuery = useQuery({
    queryKey: ["state"],
    queryFn: api.getState,
  });

  const settingsQuery = useQuery({
    queryKey: ["settings"],
    queryFn: api.getSettings,
  });

  const devicesQuery = useQuery({
    queryKey: ["devices"],
    queryFn: api.getDevices,
  });

  React.useEffect(() => {
    if (!keymapQuery.data) return;
    hydrateKeymap(keymapQuery.data);
  }, [hydrateKeymap, keymapQuery.data]);

  React.useEffect(() => {
    const activeFn = stateQuery.data?.active_fn;
    if (
      typeof activeFn !== "number" ||
      !Number.isInteger(activeFn) ||
      activeFn < 0 ||
      activeFn > 4
    ) {
      return;
    }
    if (lastSyncedFnRef.current === activeFn) return;
    lastSyncedFnRef.current = activeFn;
    setSelectedProfile(`fn${activeFn}` as LayerId);
  }, [stateQuery.data?.active_fn, setSelectedProfile]);

  React.useEffect(() => {
    const rgb = stateQuery.data?.led_status_color;
    if (Array.isArray(rgb) && rgb.length === 3) {
      document.documentElement.style.setProperty(
        "--kb-led-color",
        `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`
      );
    }
  }, [stateQuery.data?.led_status_color]);

  const saveKeymapMutation = useMutation({
    mutationFn: api.putKeymap,
    onSuccess: () => {
      markSaved();
      setForceShowKeymapErrors(false);
      queryClient.invalidateQueries({ queryKey: ["keymap"] });
      toast.success("配置已保存到 keymap.yaml 并热重载");
    },
    onError: (err: Error) => {
      toast.error(`保存失败: ${err.message}`);
    },
  });

  const switchLayerMutation = useMutation({
    mutationFn: api.switchLayer,
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["state"] });
      toast.success(`已切换当前硬件层到 Fn${res.active_fn}`);
    },
    onError: (err: Error) => {
      toast.error(`切换层失败: ${err.message}`);
    },
  });

  const previewLedMutation = useMutation({
    mutationFn: (color: string) => api.previewLed(color, 1500),
    onSuccess: (_res, color) => {
      toast.success(`已发送试灯 ${color} (1.5s)`);
    },
    onError: (err: Error) => {
      toast.error(`试灯失败: ${err.message}`);
    },
  });

  const saveSettingsMutation = useMutation({
    mutationFn: (patch: HotSettingsPatch) => api.putSettings(patch),
    onSuccess: (updated) => {
      queryClient.setQueryData(["settings"], updated);
      queryClient.invalidateQueries({ queryKey: ["state"] });
      queryClient.invalidateQueries({ queryKey: ["layout"] });
      toast.success("全局设置已热更新并写入 settings.yaml");
    },
    onError: (err: Error) => {
      toast.error(`设置保存失败: ${err.message}`);
    },
  });

  const reconnectMutation = useMutation({
    mutationFn: api.reconnectDevice,
    onSuccess: (res) => {
      queryClient.invalidateQueries({ queryKey: ["devices"] });
      queryClient.invalidateQueries({ queryKey: ["state"] });
      if (res.device_mode === "real") {
        toast.success("已成功连接真实 KB1 硬件");
      } else {
        toast.info(res.warnings?.[0] || "未检测到真实硬件，继续使用模拟设备");
      }
    },
    onError: (err: Error) => {
      toast.error(`重连失败: ${err.message}`);
    },
  });

  const actionMap = React.useMemo(
    () => new Map((actionsQuery.data || []).map((a) => [a.name, a])),
    [actionsQuery.data]
  );

  const handleSaveKeymap = () => {
    if (!keymapDraft) return;
    const issues = validateKeymapDraft(keymapDraft, actionMap);
    if (issues.length > 0) {
      setForceShowKeymapErrors(true);
      toast.error(issues[0]);
      return;
    }
    saveKeymapMutation.mutate(keymapDraft);
  };

  const handleTestStep = async (step: ActionStep) => {
    const key = `${selectedProfile}-${selectedControlId}-${selectedTrigger}`;
    setTestingStepKey(key);
    try {
      const res = await api.testAction(step.action, step.params || {});
      queryClient.invalidateQueries({ queryKey: ["state"] });
      if (res.ok) {
        toast.success(`试跑成功: ${res.message || step.action}`);
      } else {
        toast.error(`试跑失败: ${res.message || step.action}`);
      }
    } catch (err) {
      toast.error(`试跑出错: ${(err as Error).message}`);
    } finally {
      setTestingStepKey(null);
    }
  };

  const isLoading =
    layoutQuery.isLoading || actionsQuery.isLoading || keymapQuery.isLoading;
  const loadError =
    layoutQuery.error || actionsQuery.error || keymapQuery.error;

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-4 px-4 pt-4 pb-20 sm:px-5 sm:pt-5 sm:pb-24">
      <Topbar
        runtimeState={stateQuery.data}
        streamStatus={streamStatus}
        themePreference={preference}
        systemDark={systemDark}
        onThemeChange={setPreference}
      />

      {loadError ? (
        <div className="flex flex-col items-start gap-3 rounded-2xl border border-[var(--danger)] bg-[var(--danger-bg)] p-5 text-sm text-[var(--danger)]">
          <p className="m-0 font-semibold">
            无法加载控制器数据：{(loadError as Error).message}
          </p>
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              layoutQuery.refetch();
              actionsQuery.refetch();
              keymapQuery.refetch();
              stateQuery.refetch();
            }}
          >
            重新加载
          </Button>
        </div>
      ) : isLoading || !layoutQuery.data || !actionsQuery.data || !keymapDraft ? (
        <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface)] p-8 text-center text-sm text-[var(--muted)]">
          正在连接 kb1hub 守护进程…
        </div>
      ) : (
        <Tabs
          value={activeTab}
          onValueChange={(v) => setActiveTab(v as WorkbenchTab)}
          className="flex flex-col gap-4"
        >
          <TabsList aria-label="控制台工作区">
            <TabsTrigger value="keymap">
              <Keyboard className="h-4 w-4" aria-hidden="true" />
              键位映射
            </TabsTrigger>
            <TabsTrigger value="led">
              <Lightbulb className="h-4 w-4" aria-hidden="true" />
              灯效规则
            </TabsTrigger>
            <TabsTrigger value="settings">
              <Settings2 className="h-4 w-4" aria-hidden="true" />
              设置与诊断
            </TabsTrigger>
          </TabsList>

          <TabsContent value="keymap" className="flex flex-col gap-4">
            <LayerBar
              layers={layoutQuery.data.layers}
              selectedProfile={selectedProfile}
              activeFn={stateQuery.data?.active_fn ?? 0}
              keymap={keymapDraft}
              isSwitchingLayer={switchLayerMutation.isPending}
              onSelectProfile={setSelectedProfile}
              onActivateLayer={(fn) => switchLayerMutation.mutate(fn)}
            />

            <div className="grid grid-cols-1 lg:grid-cols-[1.05fr_1fr] gap-4 items-start">
              <Kb1Deck
                layout={layoutQuery.data}
                keymap={keymapDraft}
                actionMap={actionMap}
                selectedProfile={selectedProfile}
                selectedControlId={selectedControlId}
                livePressedControls={livePressedControls}
                hostDisplayName={stateQuery.data?.host?.display_name}
                onSelectControl={setSelectedControlId}
              />

              <ActionEditor
                layout={layoutQuery.data}
                actions={actionsQuery.data}
                actionMap={actionMap}
                keymap={keymapDraft}
                selectedProfile={selectedProfile}
                selectedControlId={selectedControlId}
                selectedTrigger={selectedTrigger}
                gesturesTiming={
                  stateQuery.data?.gestures || layoutQuery.data.gestures
                }
                hostPlatform={stateQuery.data?.host?.platform}
                forceShowErrors={forceShowKeymapErrors}
                onTestStep={handleTestStep}
                testingStepKey={testingStepKey}
              />
            </div>
          </TabsContent>

          <TabsContent value="led">
            <LedRulesPanel
              keymap={keymapDraft}
              layers={layoutQuery.data.layers}
              runtimeState={stateQuery.data}
              forceShowErrors={forceShowKeymapErrors}
              onPreviewLed={(color) => previewLedMutation.mutate(color)}
            />
          </TabsContent>

          <TabsContent value="settings">
            <SettingsDiagnosticsPanel
              settings={settingsQuery.data}
              devices={devicesQuery.data}
              runtimeState={stateQuery.data}
              isSavingSettings={saveSettingsMutation.isPending}
              isReconnecting={reconnectMutation.isPending}
              onSaveSettings={(patch) => saveSettingsMutation.mutate(patch)}
              onReconnectDevice={() => reconnectMutation.mutate()}
              onRefreshDevices={() => devicesQuery.refetch()}
            />
          </TabsContent>
        </Tabs>
      )}

      <UnsavedChangesBar
        dirty={dirty}
        isSaving={saveKeymapMutation.isPending}
        onSave={handleSaveKeymap}
        onDiscard={() => {
          discardDraft();
          setForceShowKeymapErrors(false);
          toast.info("已恢复到上次保存的配置");
        }}
      />
    </div>
  );
}

export function createAppQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: 1,
        refetchOnWindowFocus: false,
      },
    },
  });
}

export default function App() {
  const [queryClient] = React.useState(() => createAppQueryClient());
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={250}>
        <WorkbenchShell />
        <Toaster richColors position="bottom-right" />
      </TooltipProvider>
    </QueryClientProvider>
  );
}
