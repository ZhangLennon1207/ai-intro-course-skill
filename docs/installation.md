# 教师项目安装与构建

使用者按 [教师使用说明](user-guide.md) 发起安装。对方WorkBuddy Agent按 [安装配置说明](../bootstrap/ai-intro-course-setup/references/installation.md) 检查原生管理能力，自动注册或更新六位专家及其实际绑定、关联目标教师项目，并合并 [教师项目指令](../configs/teacher-project.md)。保留已有无关配置，仅在用户要求时新建项目。

默认选择“人工智能概论教师专家团”或“人工智能概论课程主管”，绑定“人工智能概论教师助手”。安装用途固定，不再询问模式。只有回读到实际资源和绑定，才能记为平台配置完成。

## 本地项目安装

没有原生管理工具时，可将源码的 `.codebuddy/agents/`、完整教学入口和八个配套Skill部署到明确指定的项目目录。文件安装脚本只依赖Python标准库；各项生成与统计按所用Skill的requirements另配：

```text
python tools/install_project.py --target "实际项目目录" --dry-run
```

检查计划后去掉 `--dry-run` 执行。先使用项目已有的资料关联。仅需本地记录入口时，用 `--materials-stdin` 从标准输入传入单行地址。保留旧的 `--materials-entry` 兼容参数，避免将真实链接写入命令历史。省略入口即可迁移旧值。

从完整安装包运行时，`scripts/install_project.py` 自动定位 `assets/course-suite`，先检查安装清单、载荷和内嵌 ZIP 的 SHA-256。从源码运行时检查必要文件、技能入口、专家绑定与文档中的本地引用。安装完成后回读实际文件。校验可以发现缺件和文件变化，不能代替对发布来源的确认。

本地入口只写到 `.codebuddy/private/ai-intro-course/materials.local.json`，同目录生成 `.gitignore`。安装回执保留配置状态和文件指纹。旧规则和回执中包含入口时，不把旧文字复制到新备份。已有备份、Git 跟踪状态和历史保持原样，分享项目前要复查。

`filesystem_installed`仅表示文件配置完成，不证明云端登记或项目选择器可见。文件更新先核对内容归属，保护用户修改，保留受管备份；失败恢复情况由实际结果报告。

本地安装器一并复制签到Skill，但不执行其代码、不读取登录凭据、不注册Windows任务。用户要求同时开启时，安装Agent再按[签到说明](../addons/workbuddy-auto-signin/references/usage.md)调用其管理脚本，核对后独立记录结果。不要直接运行上游覆盖固定名称任务的安装器，也不要重复创建WorkBuddy原生签到任务。

周报的脚本、HTML模板、信源兜底及定时提示模板也一并安装。该过程不联网生成新闻、不安装Pillow、不创建周报定时任务、不发布。用户明确要求定期生成时，按[周报说明](../addons/ai-frontier-weekly/references/workbuddy-setup.md)接入WorkBuddy原生任务；没有实际工具时不把JSON模板当登记。原生项目推荐关联教师助手与周报Skill，专家仍只固定绑定教学Skill。

五项制作Skill同样完整部署，包含脚本、参考、依赖和经审查的默认模板或演示资产。只有清单明确列出的示例CSV和空白PPTX允许分发，真实学生表格、教师课件和输出文档仍排除。安装不自动出卷、分析成绩或改正式知识点表。

需要运行依赖时，安装Agent读取各Skill的requirements，在目标项目专属环境中配置并验证；已有可用环境可复用，不把安装写入全局Python。包内脚本、依赖导入、本地文件生成、平台注册及实际委派是不同验证层次，分别记录，不能相互替代。

## 构建交付包

开发环境安装 `requirements-dev.txt` 中的依赖，运行 `python tools/build_packages.py`，在 `dist/` 生成：

| 文件 | 用途 |
| --- | --- |
| `ai-intro-course-setup-1.6.1.zip` | 默认交付，含完整教师套件及所有独立ZIP |
| `ai-intro-course-team-1.6.1.zip` | 原生教师专家团资产包 |
| `ai-intro-course-1.6.1-workbuddy.zip` | 共享教学入口 |
| `seminar-facilitation-1.6.1-workbuddy.zip` | 独立研讨主持Skill，团队包中也完整包含 |
| `ai-course-slides-1.6.1-workbuddy.zip` | 实际PPTX制作 |
| `ai-course-handout-1.6.1-workbuddy.zip` | Word讲义 |
| `ai-course-assessment-1.6.1-workbuddy.zip` | 出题组卷与量规 |
| `ai-course-analytics-1.6.1-workbuddy.zip` | 作答与成绩分析 |
| `ai-course-visual-1.6.1-workbuddy.zip` | SVG/PNG教学关系图 |
| `ai-frontier-weekly-1.6.1-workbuddy.zip` | AI周报 |
| `workbuddy-auto-signin-1.6.1-workbuddy.zip` | 签到与成长中心 |
| `ai-intro-course-source-1.6.1.zip` | 排除本地配置和真实课程原件的源码 |

原生团队ZIP包含六位专家及其绑定的教学入口、研讨Skill；完整快捷安装包另含五项制作能力、周报与签到。研讨Skill也提供独立ZIP，登记时按ID复用，不能因为它同时在团队和独立包里就创建两份。打包器校验完整依赖与固定签到上游，不联网安装或执行账号操作。

GitHub更新不会自动同步到已安装WorkBuddy；使用新包发起更新并复测登记、关联和正文读取。

平台依据沿用2026-11-11核对的[专家管理说明](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Expert-Center)、[项目配置说明](https://www.workbuddy.cn/docs/workbuddy/From-Beginner-to-Expert-Guide/Function-Description/Project)和[技能规范](https://open.workbuddy.cn/docs/skill)。原生资产格式不证明客户端存在本地“上传专家团”按钮；实际能力仍须在接收端确认。
