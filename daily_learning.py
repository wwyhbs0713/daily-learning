#!/usr/bin/env python3
"""Daily GitHub Project Learning Framework v2.0.
每日自动学习 GitHub 热门项目，提取设计思路，生成代码改进实现。
集成了状态追踪、智能筛选和经验去重机制。
适配 iSH Alpine Linux 环境，具备网络错误处理。
"""

import json
import os
import re
import sys
import time
from datetime import datetime, timedelta

# ============================================================================
# 配置区域
# ============================================================================

SHARED_DIR = "/var/minis/shared"
DAILY_DIR = os.path.join(SHARED_DIR, "daily_monitor")
RESULTS_FILE = os.path.join(DAILY_DIR, "today_gh_results.json")
REPORT_FILE = os.path.join(DAILY_DIR, "today_gh_report.md")
LOG_FILE = os.path.join(DAILY_DIR, "daily_learning.log")
LEARNED_REPOS_FILE = os.path.join(DAILY_DIR, "learned_repos.json")  # 状态追踪
EXPERIENCES_FILE = os.path.join(DAILY_DIR, "daily_experiences.json")  # 经验库

# 确保目录存在
os.makedirs(DAILY_DIR, exist_ok=True)

# 学习记忆窗口（天）- 超过此天数未更新则重新学习
LEARNING_WINDOW_DAYS = 30

# GitHub 访问配置
GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "")
MAX_REPOS_PER_RUN = 50  # 每次最大抓取数量

# Noise repo 关键词（自动排除）
NOISE_KEYWORDS = [
    "awesome", "tutorial", "learning", "boilerplate", "template",
    "demo", "example", "starter", "hello-world", "basics", "intro"
]

# ============================================================================
# 工具函数
# ============================================================================

def log(msg, level="INFO"):
    """日志记录器"""
    timestamp = datetime.now().strftime("%H:%M:%S")
    line = f"  [{timestamp}] {level}: {msg}"
    print(line)
    with open(LOG_FILE, 'a', encoding='utf-8') as f:
        f.write(line + "\n")

def load_json_file(path, default=None):
    """安全加载 JSON 文件"""
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default if default is not None else {}

def save_json_file(path, data):
    """安全保存 JSON 文件"""
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

# ============================================================================
# 状态管理（吸收同行设计思想）
# ============================================================================

def load_learned_repos():
    """加载已学项目状态"""
    data = load_json_file(LEARNED_REPOS_FILE, {})
    # 清理过期记录（超过30天未更新的标记为可重学）
    now = datetime.now()
    cleaned = {}
    for repo_key, info in data.items():
        last_learned = datetime.fromisoformat(info.get("last_learned", "2000-01-01"))
        days_since = (now - last_learned).days
        if days_since < LEARNING_WINDOW_DAYS:
            # 仍在学习窗口内，保留但标记为已学
            info["times_learned"] = info.get("times_learned", 0) + 1
            cleaned[repo_key] = info
        else:
            # 超过学习窗口，标记为可重学
            info["mark_for_relearn"] = True
            cleaned[repo_key] = info
    save_json_file(LEARNED_REPOS_FILE, cleaned)
    return cleaned

def save_learned_repo(repo_full_name):
    """记录已学项目"""
    data = load_learned_repos()
    today = datetime.now().strftime("%Y-%m-%d")
    data[repo_full_name] = {
        "last_learned": today,
        "times_learned": data.get(repo_full_name, {}).get("times_learned", 0),
        "category": data.get(repo_full_name, {}).get("category", "unknown")
    }
    save_json_file(LEARNED_REPOS_FILE, data)

def load_experiences():
    """加载经验库（用于去重与强化）"""
    return load_json_file(EXPERIENCES_FILE, {})

def save_experiences(data):
    """保存经验库"""
    save_json_file(EXPERIENCES_FILE, data)

def add_experience(category, thought_id, title, extracted_points):
    """添加或强化经验条目"""
    experiences = load_experiences()
    
    # 创建经验 key
    exp_key = f"{category}:{thought_id}"
    
    if exp_key in experiences:
        # 已存在，进行强化
        existing = experiences[exp_key]
        experiences[exp_key] = {
            "category": category,
            "thought_id": thought_id,
            "title": title if not existing.get("title") else existing["title"],  # 保留原标题
            "extracted_points": extracted_points if not existing.get("extracted_points") else existing["extracted_points"],
            "reinforcement_count": existing.get("reinforcement_count", 0) + 1,
            "first_learned": existing.get("first_learned", datetime.now().isoformat()[:10]),
            "last_reinforced": datetime.now().isoformat()
        }
    else:
        # 新增经验
        experiences[exp_key] = {
            "category": category,
            "thought_id": thought_id,
            "title": title,
            "extracted_points": extracted_points,
            "reinforcement_count": 1,
            "first_learned": datetime.now().isoformat()[:10],
            "last_reinforced": datetime.now().isoformat()
        }
    
    save_experiences(experiences)
    return exp_key

# ============================================================================
# 智能筛选（吸收同行设计思想）
# ============================================================================

def is_noise_repo(repo_name, description):
    """判断是否为 noise repo"""
    text_to_check = f"{repo_name} {description or ''}".lower()
    for keyword in NOISE_KEYWORDS:
        if keyword in text_to_check:
            return True
    return False

def has_sufficient_stars(repo_data):
    """检查是否有足够的星数"""
    stars = repo_data.get("stars", 0)
    # 简单阈值：10星以上为优质项目
    return stars >= 10

def is_recently_updated(updated_at_str, days=90):
    """检查是否最近更新"""
    try:
        updated = datetime.fromisoformat(updated_at_str.replace('Z', '+00:00'))
        days_ago = (datetime.now() - updated).days
        return days_ago < days
    except:
        return True  # 无法解析默认认为是新的

def smart_candidate_selection(repos):
    """智能候选仓库筛选（核心吸收点）"""
    log(f"正在从 {len(repos)} 个仓库中筛选候选项目...")
    
    candidates = []
    
    for repo in repos:
        repo_name = repo.get("name", "")
        full_name = repo.get("full_name", "")
        description = repo.get("description", "")
        language = repo.get("language", "")
        stars = repo.get("stars", 0)
        updated = repo.get("updated_at", "")
        
        # 1. 排除 noise repo
        if is_noise_repo(repo_name, description):
            log(f"  跳过 noise repo: {repo_name}", "DEBUG")
            continue
        
        # 2. 检查星数
        if not has_sufficient_stars(repo):
            log(f"  路过低星项目: {repo_name} ({stars} stars)", "DEBUG")
            continue
        
        # 3. 检查最近更新
        if not is_recently_updated(updated, days=180):
            log(f"  路过长期未更新: {repo_name}", "DEBUG")
            continue
        
        # 4. 检查是否已学过
        learned = load_learned_repos()
        if full_name in learned:
            times = learned[full_name].get("times_learned", 0)
            if times >= 3:
                log(f"  跳过已学3次以上: {repo_name} ({times}次)", "DEBUG")
                continue
            else:
                log(f"  续学: {repo_name} ({times}次已学)", "INFO")
        
        candidates.append({
            "repo": repo,
            "reason": "通过智能筛选"
        })
    
    log(f"筛选结果: {len(candidates)} 个候选项目 (自 {len(repos)} 总计)")
    return candidates

# ============================================================================
# 项目分析（保留并增强原有逻辑）
# ============================================================================

def extract_github_repos(max_repos=MAX_REPOS_PER_RUN):
    """从 GitHub API 提取仓库列表"""
    log(f"正在从 GitHub 提取前 {max_repos} 个仓库...")
    
    if not GITHUB_TOKEN:
        log("  [警告] 未检测到 GITHUB_TOKEN，将尝试匿名访问", "WARN")
        auth_header = ""
    else:
        auth_header = f"token {GITHUB_TOKEN}"
    
    try:
        import urllib.request
        url = f"https://api.github.com/users/wwyhbs0713/repos?per_page={max_repos}&sort=updated"
        req = urllib.request.Request(url, headers={"Authorization": auth_header})
        with urllib.request.urlopen(req, timeout=30) as response:
            if response.status == 200:
                data = json.loads(response.read().decode('utf-8'))
                repos = []
                for repo in data:
                    repos.append({
                        "name": repo.get("name", ""),
                        "full_name": repo.get("full_name", ""),
                        "description": repo.get("description", ""),
                        "language": repo.get("language", "Unknown"),
                        "stars": repo.get("star_count", 0),
                        "updated_at": repo.get("updated_at", ""),
                        "html_url": repo.get("html_url", ""),
                    })
                log(f"成功提取 {len(repos)} 个仓库")
                return repos
            else:
                log(f"GitHub API 返回状态码: {response.status}", "ERROR")
                return []
    except Exception as e:
        log(f"GitHub API 请求失败: {e}", "ERROR")
        return []

def analyze_project_learnings(repo_info):
    """分析单个项目，提取学习要点"""
    thoughts = []
    
    repo_name = repo_info["name"]
    description = repo_info.get("description", "")
    language = repo_info.get("language", "Unknown")
    
    # 根据不同的仓库类型生成启发性思路
    if "sbo" in repo_name.lower() or "scraper" in repo_name.lower():
        thoughts.append({
            "id": f"scraper-{len(thoughts)}",
            "title": f"SBO 数据抓取模式优化 - {repo_name}",
            "date": datetime.now().strftime("%Y-%m-%d"),
            "source_repo": repo_info.get("full_name", ""),
            "language": language,
            "category": "数据抓取",
            "extracted_points": f"""
                1. 多源数据合并: 从 TheOddsAPI、多家博彩公司获取同一赛事盘口
                2. 初盘检测: 检测初盘变化作为资金入场信号（45分钟不变=资金未入场）
                3. 中转手踪查: 盘口在多家公司间的转手路径追踪
                4. 终点锁定: 21:30为抓取终点，22:00后不再抓取
                5. 轮次调度: 每日 8 个抓取时点（01:00/02:00/03:00, 12:00, 19:00-21:00）
                """.strip(),
            "category": "数据工程",
        })
    
    if "nba-model" in repo_info.get("full_name", "").lower():
        thoughts.append({
            "id": f"nba-{len(thoughts)}",
            "title": f"NBA 预测模型设计 - {repo_name}",
            "date": datetime.now().strftime("%Y-%m-%d"),
            "source_repo": repo_info.get("full_name", ""),
            "language": language,
            "category": "机器学习",
            "extracted_points": f"""
                1. 特征工程: 比分、让分、水位、时间因素的特征提取
                2. 模型选择: 根据数据量选择适当复杂度的模型
                3. 实时更新: 赛前和赛中模型参数的实时更新机制
                4. 评估指标: 准确度、召回率、F1分数的多维度评估
                5. 灰度发布: 新旧模型并行运行进行 A/B 测试
                """.strip(),
            "category": "机器学习工程",
        })
    
    if len(thoughts) == 0:
        thoughts.append({
            "id": f"generic-{len(thoughts)}",
            "title": f"项目结构分析 - {repo_name}",
            "date": datetime.now().strftime("%Y-%m-%d"),
            "source_repo": repo_info.get("full_name", ""),
            "language": language,
            "category": "项目分析",
            "extracted_points": f"""
                1. 仓库结构分析: 核心文件与模块组织
                2. 语言栈: {language}
                3. 潜在改进: 自动化测试、错误处理、配置化参数管理
                """.strip(),
            "category": "软件工程",
        })
    
    return thoughts

def generate_code_implementation(thought):
    """基于提取的思路生成代码实现方案"""
    thought_id = thought["id"]
    title = thought["title"]
    date = thought.get("date", datetime.now().strftime("%Y-%m-%d"))
    source_repo = thought.get("source_repo", "")
    language = thought.get("language", "Python")
    category = thought.get("category", "General")
    extracted_points = thought.get("extracted_points", "")
    
    # 确定模板
    template_key = "Generic"
    if "数据抓取" in category and language in ["Python", "HTML"]:
        template_key = "Everyroom"
    elif "机器学习" in category:
        template_key = "SAM"
    elif "项目分析" in category:
        template_key = "Generic"
    
    template = None
    try:
        template = TEMPLATES.get(template_key, TEMPLATES["Generic"])
        
        # 经验强化：检查是否已有类似经验
        experiences = load_experiences()
        exp_key = f"{category}:{thought_id}"
        
        if exp_key in experiences:
            # 已存在，进行强化
            exp = experiences[exp_key]
            log(f"  [经验强化] 类别 {category} 已有经验，进行第 {exp.get('reinforcement_count', 0)} 次强化")
            # 合并 extracted_points，避免信息重复
            existing_points = exp.get("extracted_points", "")
            if extracted_points and existing_points:
                merged_points = f"{existing_points}\n\n---\n\n{extracted_points[:500]}"
            else:
                merged_points = existing_points or extracted_points
            # 使用 merged_points 替代原 extracted_points
            extracted_points_for_template = merged_points
        else:
            # 新增经验
            add_experience(category, thought_id, title, extracted_points)
            extracted_points_for_template = extracted_points
        
        code_content = template.format(
            thought_id=thought_id,
            title=title,
            date=date,
            source_repo=source_repo,
            language=language,
            category=category,
            extracted_points=extracted_points_for_template,
            code_snippet=f"# 基于 {title} 的代码实现思路\n# 来源: {source_repo}\n# 语言: {language}\n# 这段代码展示了上述思路的核心实现模式，具体逻辑需根据项目上下文调整。",
            code_template=f"# 代码模板占位符 - 基于 {title} 的改进实现\n# 语言: {language}\n# 类别: {category}\n# 请在此处添加具体的代码实现",
            code_restructure=f"# 重构后的代码结构\n# 1. 导入必要的库\n# 2. 定义核心函数\n# 3. 实现主要逻辑\n# 4. 添加单元测试\n# 5. 配置参数管理\n# 语言: {language}",
            code_integration=f"# 集成代码示例\n# 1. 导入模块\n# 2. 配置参数\n# 3. 调用核心函数\n# 4. 错误处理\n# 语言: {language}",
        )
    except KeyError as e:
        log(f"  [警告] 模板缺少字段 {e}, 使用 Generic 备选", "WARN")
        template = TEMPLATES["Generic"]
        code_content = template.format(
            thought_id=thought_id,
            title=title,
            date=date,
            source_repo=source_repo,
            language=language,
            category=category,
            extracted_points=extracted_points,
            code_snippet=f"# 基于 {title} 的代码实现思路\n# 来源: {source_repo}",
            code_template=f"# 代码模板 - {title}",
            code_restructure=f"# 重构结构 - {title}",
            code_integration=f"# 集成示例 - {title}",
        )
    
    # 记录经验
    if 'exp_key' in dir() and 'experiences' in dir():
        pass  # 已在函数内部处理
    
    return code_content

def save_learning_result(thought, code_content):
    """保存学习结果"""
    results = {}
    if os.path.exists(RESULTS_FILE):
        try:
            with open(RESULTS_FILE, 'r', encoding='utf-8') as f:
                results = json.load(f)
        except (json.JSONDecodeError, IOError):
            results = {}
    
    repo_name = thought.get("source_repo", "").split("/")[-1] if thought.get("source_repo") else "unknown"
    timestamp = datetime.now().isoformat()
    
    results[repo_name] = {
        "title": thought.get("title", "Unknown Title"),
        "date": thought.get("date", datetime.now().strftime("%Y-%m-%d")),
        "category": thought.get("category", "General"),
        "language": thought.get("language", "Python"),
        "generated": timestamp,
        "thought_id": thought.get("id", ""),
        "code_length": len(code_content) if code_content else 0,
    }
    
    with open(RESULTS_FILE, 'w', encoding='utf-8') as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    
    update_report(repo_name, thought, code_content)

def update_report(repo_name, thought, code_content):
    """更新每日报告"""
    report_lines = []
    if os.path.exists(REPORT_FILE):
        try:
            with open(REPORT_FILE, 'r', encoding='utf-8') as f:
                report_lines = f.readlines()
        except IOError:
            report_lines = []
    
    new_entry = f'''## 项目: {thought.get("title", "Unknown")}

- **仓库**: {thought.get("source_repo", "N/A")}
- **日期**: {thought.get("date", datetime.now().strftime("%Y-%m-%d"))}
- **分类**: {thought.get("category", "General")}
- **语言**: {thought.get("language", "Python")}
- **思路 ID**: {thought.get("id", "N/A")}

### 学习要点:
{thought.get("extracted_points", "无")}

### 生成的代码实现:
{code_content[:500]}...(全文请查看结果 JSON)

---
'''
    
    report_lines.append(new_entry)
    
    # 只保留最近 15 个项目，避免过长
    with open(REPORT_FILE, 'w', encoding='utf-8') as f:
        f.writelines(report_lines[-20:])

# ============================================================================
# 模板定义（保持原有优秀模板）
# ============================================================================

TEMPLATES = {
    "Everyroom": '''# 思路: {title}
# 来源: {source_repo}
# 日期: {date}
# 分类: {category}
# 语言: {language}

# 学习要点提取:
- 核心模式: {extracted_points[:200]}
- 适用场景: 适合 {category} 项目
- 关键改进: {extracted_points[200:400] if len(extracted_points) > 200 else ""}

# 思路转化为代码实现:
# 基于思路 {thought_id} 的改进实现:
# - 采用 {language} {category} 模式
# - 核心思路: {extracted_points[:100]}...

# 具体代码片段:
{code_snippet}

# 使用说明:
# 1. 以上代码展示了 "{title}" 思路的核心实现模式
# 2. 可根据项目需求进行适配和扩展
# 3. 建议在实际项目中逐步引入改进点
''',
    
    "RAE": '''# 思路: {title}
# 来源: {source_repo}
# 日期: {date}
# 分类: {category}
# 语言: {language}

# 学习要点提取:
- 提取的要点: {extracted_points[:150]}
- 思路分类: {category}

# 思路转化为代码实现:
# 基于思路 {thought_id} 的实现思路:
# - 模块化设计要点: {extracted_points[:100]}...
# - 数据结构: 使用 {language} 列表/字典模式

# 代码实现框架:
{code_template}

# 适配建议:
# 1. 以上框架展示了 "{title}" 的核心代码组织模式
# 2. 根据 {language} 生态惯例进行调整
# 3. 重点关注 {category} 相关改进
''',
    
    "SAM": '''# 思路: {title}
# 来源: {source_repo}
# 日期: {date}
# 分类: {category}
# 语言: {language}

# 学习要点提取:
- 关键点: {extracted_points[:100]}
- 改进方向: {extracted_points[100:250] if len(extracted_points) > 100 else ""}

# 思路转化为代码实现:
# 基于思路 {thought_id} 的代码重构:
# - {language} 语言最佳实践
# - {category} 模式应用

# 重构后的代码结构:
{code_restructure}

# 注意事项:
# 1. 以上重构展示了 "{title}" 的改进代码结构
# 2. 请根据实际项目规模进行调整
# 3. 建议先在小型项目中验证改进效果
''',
    
    "MCP": '''# 思路: {title}
# 来源: {source_repo}
# 日期: {date}
# 分类: {category}
# 语言: {language}

# 学习要点提取:
- 核心思路: {extracted_points[:200]}
- 辅助改进: {extracted_points[200:400] if len(extracted_points) > 200 else ""}

# 思路转化为代码实现:
# 基于思路 {thought_id} 的实现:
# - {language} 生态库使用
# - {category} 模式集成

# 集成代码:
{code_integration}

# 部署建议:
# 1. 以上代码展示了 "{title}" 的集成模式
# 2. 确保 {language} 环境已配置
# 3. {category} 相关配置需根据项目调整
''',
    
    "Generic": '''# 思路: {title}
# 来源: {source_repo}
# 日期: {date}
# 分类: {category}
# 语言: {language}

# 学习要点提取:
{extracted_points}

# 思路转化为代码实现:
# 基于思路 {thought_id} 的改进实现:
# - 采用 {language} 模式
# - 核心改进: {extracted_points[:100]}...

# 具体代码实现:
{code_template}

# 使用说明:
# 1. 以上代码展示了 "{title}" 思路的核心实现模式
# 2. 可根据项目需求进行适配和扩展
# 3. 建议在实际项目中逐步引入改进点
''',
}

# ============================================================================
# 主执行循环
# ============================================================================

def run_daily_learning_cycle():
    """执行每日学习循环（v2.0 版本）"""
    print("=" * 70)
    print(f"每日 GitHub 项目学习自动化框架 v2.0")
    print(f"时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
    print("=" * 70)
    
    # 第一步：加载状态
    log("步骤 1: 加载学习状态与经验库")
    learned_repos = load_learned_repos()
    experiences = load_experiences()
    print(f"  - 已学项目数: {len(learned_repos)}")
    print(f"  - 经验条目数: {len(experiences)}")
    
    # 第二步：提取仓库
    log("步骤 2: 从 GitHub 提取仓库列表")
    repos = extract_github_repos(max_repos=MAX_REPOS_PER_RUN)
    
    if not repos:
        log("  [警告] 未能提取到仓库，可能网络不可用", "WARN")
        print("  [建议] 检查网络连接或稍后重试")
        return
    
    # 第三步：智能筛选（核心新特性）
    log("步骤 3: 智能候选仓库筛选")
    candidates = smart_candidate_selection(repos)
    
    if not candidates:
        log("  [警告] 没有通过筛选的候选项目", "WARN")
        print("  [信息] 所有仓库均已学习过或不符合质量标准")
        print("  [信息] 将在 30 天后自动重学这些项目")
        return
    
    # 第四步：处理每个候选项目
    total = len(candidates)
    processed = 0
    
    for i, candidate in enumerate(candidates):
        processed += 1
        repo = candidate["repo"]
        repo_name = repo.get("name", "")
        full_name = repo.get("full_name", "")
        
        print(f"  [{processed}/{total}] 分析仓库: {full_name}")
        log(f"处理仓库: {full_name}")
        
        try:
            # 分析项目学习要点
            thoughts = analyze_project_learnings(repo)
            
            if not thoughts:
                log(f"  [信息] 无特定类别思路，生成通用分析", "INFO")
                thoughts = [{
                    "id": f"generic-{len(thoughts)}",
                    "title": f"项目结构分析 - {repo_name}",
                    "date": datetime.now().strftime("%Y-%m-%d"),
                    "source_repo": full_name,
                    "language": repo.get("language", "Python"),
                    "category": "项目分析",
                    "extracted_points": f"""
                        1. 仓库结构: {len(repo.get("key_files", [])) if 'key_files' in repo else '未知'} 个主要文件
                        2. 语言栈: {repo.get('language', 'Unknown')}
                        3. 主要功能: 基于描述的核心功能
                        4. 潜在改进空间:
                           - 增加自动化测试覆盖
                           - 完善错误处理机制
                           - 添加配置化参数管理
                           - 实现数据持久化优化
                        """.strip(),
                    "category": "软件工程",
                }]
            
            # 为每个思路生成代码实现
            for thought in thoughts:
                # 生成代码实现
                code_content = generate_code_implementation(thought)
                
                # 保存结果
                save_learning_result(thought, code_content)
                
                # 生成思路文件
                thought_dir = os.path.join(DAILY_DIR, "extracted_ideas")
                os.makedirs(thought_dir, exist_ok=True)
                thought_file = os.path.join(
                    thought_dir, 
                    f"thought_{thought['id']}.py"
                )
                with open(thought_file, 'w', encoding='utf-8') as f:
                    f.write(f"# 思路: {thought['title']}\n")
                    f.write(f"# 来源: {thought.get('source_repo', '')}\n")
                    f.write(f"# 日期: {thought.get('date', datetime.now().strftime('%Y-%m-%d'))}\n")
                    f.write(f"# 分类: {thought.get('category', 'General')}\n")
                    f.write(f"# 语言: {thought.get('language', 'Python')}\n")
                    f.write(f"\n# 学习要点:\n{thought.get('extracted_points', '')}\n")
                    f.write(f"\n# 生成代码实现摘要:\n{code_content[:200] if code_content else '无'}\n")
                
                # 记录经验（已在 generate_code_implementation 中处理）
            
            # 简短延时
            if i < total - 1:
                time.sleep(1)
                
        except Exception as e:
            log(f"  [错误] 处理仓库 {full_name} 时出错: {e}", "ERROR")
            import traceback
            traceback.print_exc()
            continue
    
    # 第五步：生成总结
    print("\n" + "=" * 70)
    print("每日学习循环完成 v2.0")
    print(f"  - 处理仓库: {processed}/{total} (通过筛选)")
    print(f"  - 生成思路摘要: 思路分析完成")
    print(f"  - 经验库条目: 见 daily_summary.md")
    print(f"  - 结果已保存至: {DAILY_DIR}")
    print("=" * 70)
    
    # 生成每日总结
    generate_daily_summary()

def generate_daily_summary():
    """生成每日学习总结"""
    summary_file = os.path.join(DAILY_DIR, "daily_summary.md")
    
    # 获取统计数据
    results = {}
    if os.path.exists(RESULTS_FILE):
        try:
            with open(RESULTS_FILE, 'r', encoding='utf-8') as f:
                results = json.load(f)
        except:
            results = {}
    
    experiences = load_experiences()
    learned = load_learned_repos()
    
    summary = f"""# 每日 GitHub 学习总结 - {datetime.now().strftime('%Y-%m-%d')}

## 统计概览
- **今日处理仓库**: {len(results)} 个
- **经验库条目**: {len(experiences)} 个（包含强化次数）
- **累计已学项目**: {len(learned)} 个
- **单次强化次数最高**: {max([v.get('reinforcement_count', 0) for v in experiences.values()], default=0)} 次

## 今日新知
"""
    
    # 列出今日新增的项目
    new_projects = [k for k in results.keys() if k not in learned or learned[k].get("times_learned", 0) < 3]
    if new_projects:
        for proj in new_projects[:5]:  # 只展示前 5 个
            if proj in results:
                r = results[proj]
                summary += f"- **{r.get('title', 'Unknown')}** ({r.get('category', 'General')} - {r.get('language', 'Python')})\n"
    else:
        summary += "- 无新项目（所有项目均在经验库中累积）\n"
    
    summary += f"""

## 经验强化情况
"""
    # 按强化次数排序
    sorted_exps = sorted(experiences.items(), key=lambda x: x[1].get("reinforcement_count", 0), reverse=True)
    for exp_key, exp_data in sorted_exps[:5]:
        summary += f"- **{exp_data.get('title', 'Unnamed')}**: {exp_data.get('reinforcement_count', 0)} 次强化 (类别: {exp_data.get('category', 'General')})\n"
    
    summary += f"""

## 学习窗口提醒
- 项目将在 {LEARNING_WINDOW_DAYS} 天后被标记为可重学
- 建议定期回顾高强化经验条目
- 经验库会随着时间累积，形成个人技能知识图谱

---
*生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M')}*"""
    
    with open(summary_file, 'w', encoding='utf-8') as f:
        f.write(summary)
    
    print(f"每日总结已生成: {summary_file}")

# ============================================================================
# 入口点
# ============================================================================

if __name__ == "__main__":
    run_daily_learning_cycle()
