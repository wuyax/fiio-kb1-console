"""kb1hub — FiiO KB1 (SayoDevice) 宿主端控制器。

C/S 架构: 本进程为核心守护进程, 未来 UI 通过 /api/v1 REST+WS 接入,
可配置键位→动作 和 状态→灯色, 全部行为由 config/*.yaml 声明。
"""

__version__ = "0.1.0"
