# Process: longhaul-harness-skill v2.0

## Goal
> 完成 longhaul-harness Skill 的 v2.0 升级，解决四大问题：OpenClaw 耦合、记忆存储异常、上下文溢出、自推进不足。

## Status
- **State**: done
- **Current Step**: 7
- **Auto Run**: true
- **Max Retries**: 3
- **Created**: 2026-04-13 00:00
- **Updated**: 2026-04-13

## Steps

### Step 1: 分析四大核心问题 ✅ done
- **Task**: 分析 longhaul-harness 当前存在的 4 个核心问题
- **Result**: 识别出 OpenClaw 耦合、记忆存储异常（jsonl+md）、上下文溢出（单文件 PROCESS.md）、自推进不足（平台心跳依赖）四大问题
- **Completed**: 2026-04-13

### Step 2: 设计 v2.0 架构方案 ✅ done
- **Task**: 基于 4 个问题制定 v2.0 升级方案
- **Result**: 设计出 4 大模块升级方案：DispatchAdapter 抽象、LanceDB 向量记忆、每任务独立进度文件、三层自推进引擎
- **Completed**: 2026-04-13

### Step 3: 编写 process-spec.md ✅ done
- **Task**: 创建每任务进度管理规范
- **Result**: 完成 references/process-spec.md，包含 REGISTRY.json 运行注册表、RUN-{id}.md 进度文件 Schema、文件驱动通信协议、上下文压缩策略、恢复机制、归档策略
- **Artifacts**: references/process-spec.md（新建）
- **Completed**: 2026-04-13

### Step 4: 编写 self-propulsion-spec.md ✅ done
- **Task**: 创建三层自推进引擎规范
- **Result**: 完成 references/self-propulsion-spec.md，包含文件驱动状态机（Layer 1）、平台心跳适配（Layer 2）、用户触发恢复（Layer 3）、动态心跳间隔、HeartbeatAdapter 接口
- **Artifacts**: references/self-propulsion-spec.md（新建）
- **Completed**: 2026-04-13

### Step 5: 重写 delegation-routing.md ✅ done
- **Task**: 重构委派路由为平台无关架构
- **Result**: 完成 references/delegation-routing.md v3.0，核心变化：硬编码三通道 → DispatchAdapter 抽象接口、OpenClaw ACP 降级为平台扩展、上下文传递改为文件驱动、宿主 Agent 自主选择分派方式
- **Artifacts**: references/delegation-routing.md（重写）
- **Completed**: 2026-04-13

### Step 6: 重写 memory-spec.md ✅ done
- **Task**: 升级记忆系统为 LanceDB 嵌入式向量存储
- **Result**: 完成 references/memory-spec.md v2.0，核心变化：LanceDB 嵌入式向量数据库、目录级物理隔离（.longhaul/memory/）、可配置嵌入提供者（hash/openai/ollama）+ 优雅降级、混合检索（向量+关键词）、MemoryStore 通用接口
- **Artifacts**: references/memory-spec.md（重写）
- **Completed**: 2026-04-13

### Step 7: 重写 SKILL.md 主文件 ✅ done
- **Task**: 整合所有 v2.0 变更到 SKILL.md
- **Result**: 完成 SKILL.md v2.0.0，包含 11 个章节：元信息（含 v1→v2 变化对照表）、初始化流程（基于 REGISTRY.json）、任务拆解（创建进度文件）、主执行循环（文件驱动交互）、任务委派（DispatchAdapter 抽象）、自推进引擎（三层架构）、自修复与回滚、项目记忆（LanceDB）、RTK 集成、脚本调用、端到端流程
- **Artifacts**: SKILL.md（重写）
- **Completed**: 2026-04-13

## Context Memory
- 决策1: 委派机制从硬编码三通道重构为 DispatchAdapter 抽象接口，宿主 Agent 自主选择分派方式
- 决策2: 记忆系统从 jsonl+md 描述升级为 LanceDB 嵌入式向量数据库，存储在项目目录 .longhaul/memory/
- 决策3: 进度管理从单文件 PROCESS.md 改为每任务独立 RUN-{id}.md，通过 REGISTRY.json 索引
- 决策4: 自推进从平台心跳依赖改为三层架构（文件驱动+平台心跳+用户触发）
- 决策5: ACP 从核心通道降级为 OpenClaw 平台扩展，acp-integration.md 加注"非 Skill 核心"

## Error Log
> (empty)

---

## v5.0.0 Upgrade: Knowledge Cards + Vector Index

### Step 1: Rewrite memory_core.py ✅ done
- **Task**: Replace v4 LanceDB-centric storage with Knowledge Cards + Vector Index engine
- **Result**: 1107 lines, all English. card_write/read/recall/update/delete, card_fission, card_reorganize, rebuild_index, card_stats, card_compact, migrate_v4_to_v5, migrate_v3_to_v5
- **Artifacts**: scripts/memory_core.py (complete rewrite)
- **Completed**: 2026-04-15

### Step 2: Rewrite lhmem.py CLI ✅ done
- **Task**: Update CLI commands for card operations (write/recall/delete/fission/reorganize)
- **Result**: 695 lines, all English. 14 subcommands: write, recall, read, update, delete, list, stats, setup, fission, reorganize, rebuild-index, migrate-v4, migrate-v3, compact
- **Artifacts**: scripts/lhmem.py (complete rewrite)
- **Completed**: 2026-04-15

### Step 3: Update SKILL.md to v5.0.0 ✅ done
- **Task**: Update version, rewrite Section 7, update delegation templates
- **Result**: version 4.0.0->5.0.0, Section 7 rewritten with card architecture, delegation templates updated to card_write/card_recall, Section 9 updated with v5.0 CLI reference
- **Artifacts**: SKILL.md (update)
- **Completed**: 2026-04-15

### Step 4: Rewrite memory-spec.md ✅ done
- **Task**: Complete rewrite of memory spec for v5.0 card architecture
- **Result**: 378 lines, all English. 9 sections: design principles, architecture, three primitives, recall protocol, write triggers, CLI reference, migration, configuration, maintenance
- **Artifacts**: references/memory-spec.md (complete rewrite)
- **Completed**: 2026-04-15

### Step 5: Update PROCESS.md ✅ done
- **Task**: Append v5.0 upgrade tracking entries
- **Artifacts**: PROCESS.md (append)
- **Completed**: 2026-04-15
