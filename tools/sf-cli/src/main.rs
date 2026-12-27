use std::env;
use std::fs::{self, File, OpenOptions};
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{self, Command};
use std::time::{Instant, SystemTime, UNIX_EPOCH};

const DEFAULT_TIMEOUT_SECONDS: u64 = 600;
const VERSION: &str = env!("CARGO_PKG_VERSION");

#[derive(Debug, Clone)]
struct LockMetadata {
    file_path: String,
    lock_file: String,
    agent_id: String,
    task_id: Option<String>,
    acquired_at: String,
    last_heartbeat: String,
    timeout_seconds: u64,
    acquired_epoch: u64,
}

fn find_repo_root(start: &Path) -> PathBuf {
    let mut current = start.to_path_buf();
    loop {
        if current.join(".git").exists() || current.join("AGENTS.md").exists() {
            return current;
        }
        if !current.pop() {
            break;
        }
    }
    start.to_path_buf()
}

fn now_epoch_secs() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

fn epoch_to_iso8601(epoch: u64) -> String {
    // Algoritmo civil Hinnant para converter segundos Unix em ISO-8601 UTC sem dependências externas
    let z = (epoch / 86400) as i64 + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = (z - era * 146097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let y = yoe as i64 + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = if m <= 2 { y + 1 } else { y };
    let rem = epoch % 86400;
    let hour = rem / 3600;
    let minute = (rem % 3600) / 60;
    let second = rem % 60;
    format!(
        "{:04}-{:02}-{:02}T{:02}:{:02}:{:02}+00:00",
        year, m, d, hour, minute, second
    )
}

fn normalize_file_path(file_path: &str, repo_root: &Path) -> (String, String) {
    let clean_input = file_path.replace('\\', "/");
    let input_path = Path::new(&clean_input);
    let root_canon = fs::canonicalize(repo_root).unwrap_or_else(|_| repo_root.to_path_buf());

    let resolved = if input_path.is_absolute() {
        fs::canonicalize(input_path).unwrap_or_else(|_| input_path.to_path_buf())
    } else {
        let joined = root_canon.join(input_path);
        fs::canonicalize(&joined).unwrap_or(joined)
    };

    let rel_str = match resolved.strip_prefix(&root_canon) {
        Ok(rel) => rel.to_string_lossy().replace('\\', "/"),
        Err(_) => clean_input.trim_start_matches('/').to_string(),
    };

    let norm_path = rel_str.to_lowercase();
    let double_dash = norm_path.replace('/', "--").replace('\\', "--");
    let mut sanitized = String::with_capacity(double_dash.len());
    for ch in double_dash.chars() {
        if ch.is_ascii_alphanumeric() || ch == '.' || ch == '_' || ch == '-' {
            sanitized.push(ch);
        } else {
            sanitized.push('_');
        }
    }
    let lock_filename = format!("{}.lock", sanitized);
    (norm_path, lock_filename)
}

fn extract_json_string(raw: &str, key: &str) -> Option<String> {
    let pattern = format!("\"{}\"", key);
    let idx = raw.find(&pattern)?;
    let after_key = &raw[idx + pattern.len()..];
    let colon_idx = after_key.find(':')?;
    let after_colon = after_key[colon_idx + 1..].trim_start();
    if after_colon.starts_with("null") {
        return None;
    }
    if !after_colon.starts_with('"') {
        return None;
    }
    let content = &after_colon[1..];
    let end_quote = content.find('"')?;
    Some(content[..end_quote].to_string())
}

fn extract_json_u64(raw: &str, key: &str) -> Option<u64> {
    let pattern = format!("\"{}\"", key);
    let idx = raw.find(&pattern)?;
    let after_key = &raw[idx + pattern.len()..];
    let colon_idx = after_key.find(':')?;
    let after_colon = after_key[colon_idx + 1..].trim_start();
    let digits: String = after_colon
        .chars()
        .take_while(|c| c.is_ascii_digit())
        .collect();
    digits.parse::<u64>().ok()
}

fn read_lock_file(lock_path: &Path) -> Option<LockMetadata> {
    let mut file = File::open(lock_path).ok()?;
    let mut raw = String::new();
    file.read_to_string(&mut raw).ok()?;

    let mtime_epoch = fs::metadata(lock_path)
        .ok()
        .and_then(|m| m.modified().ok())
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .map(|d| d.as_secs())
        .unwrap_or_else(now_epoch_secs);

    let file_path = extract_json_string(&raw, "file_path")?;
    let lock_file = extract_json_string(&raw, "lock_file").unwrap_or_else(|| {
        lock_path
            .file_name()
            .unwrap_or_default()
            .to_string_lossy()
            .to_string()
    });
    let agent_id = extract_json_string(&raw, "agent_id")?;
    let task_id = extract_json_string(&raw, "task_id");
    let acquired_at =
        extract_json_string(&raw, "acquired_at").unwrap_or_else(|| epoch_to_iso8601(mtime_epoch));
    let last_heartbeat = extract_json_string(&raw, "last_heartbeat")
        .unwrap_or_else(|| epoch_to_iso8601(mtime_epoch));
    let timeout_seconds = extract_json_u64(&raw, "timeout_seconds").unwrap_or(DEFAULT_TIMEOUT_SECONDS);
    let acquired_epoch = extract_json_u64(&raw, "acquired_epoch").unwrap_or(mtime_epoch);

    Some(LockMetadata {
        file_path,
        lock_file,
        agent_id,
        task_id,
        acquired_at,
        last_heartbeat,
        timeout_seconds,
        acquired_epoch,
    })
}

fn serialize_lock_metadata(meta: &LockMetadata) -> String {
    let task_val = match &meta.task_id {
        Some(t) => format!("\"{}\"", t.replace('"', "\\\"")),
        None => "null".to_string(),
    };
    format!(
        "{{\n  \"file_path\": \"{}\",\n  \"lock_file\": \"{}\",\n  \"agent_id\": \"{}\",\n  \"task_id\": {},\n  \"acquired_at\": \"{}\",\n  \"last_heartbeat\": \"{}\",\n  \"timeout_seconds\": {},\n  \"acquired_epoch\": {}\n}}\n",
        meta.file_path,
        meta.lock_file,
        meta.agent_id,
        task_val,
        meta.acquired_at,
        meta.last_heartbeat,
        meta.timeout_seconds,
        meta.acquired_epoch
    )
}

fn is_lock_stale(lock_path: &Path, meta: Option<&LockMetadata>, timeout_seconds: u64) -> bool {
    let now = now_epoch_secs();
    let mtime = fs::metadata(lock_path)
        .ok()
        .and_then(|m| m.modified().ok())
        .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let ref_epoch = meta.map(|m| m.acquired_epoch.max(mtime)).unwrap_or(mtime);
    now.saturating_sub(ref_epoch) >= timeout_seconds
}

fn cmd_lock(args: &[String], repo_root: &Path) -> i32 {
    if args.is_empty() {
        eprintln!("Uso: sf lock <check|acquire|release|list|clean|release-all> [opções]");
        return 1;
    }
    let sub = args[0].as_str();
    let locks_dir = repo_root.join(".locks");
    let _ = fs::create_dir_all(&locks_dir);

    match sub {
        "acquire" => {
            if args.len() < 2 {
                eprintln!("[ERRO] Informe o caminho do arquivo: sf lock acquire <file> [--agent <id>]");
                return 1;
            }
            let target_file = &args[1];
            let mut agent_id = "agent-cli".to_string();
            let mut task_id: Option<String> = None;
            let mut timeout = DEFAULT_TIMEOUT_SECONDS;
            let mut allow_multiple = false;

            let mut i = 2;
            while i < args.len() {
                match args[i].as_str() {
                    "--agent" if i + 1 < args.len() => {
                        agent_id = args[i + 1].clone();
                        i += 2;
                    }
                    "--task" if i + 1 < args.len() => {
                        task_id = Some(args[i + 1].clone());
                        i += 2;
                    }
                    "--timeout" if i + 1 < args.len() => {
                        timeout = args[i + 1].parse().unwrap_or(DEFAULT_TIMEOUT_SECONDS);
                        i += 2;
                    }
                    "--allow-multiple" => {
                        allow_multiple = true;
                        i += 1;
                    }
                    _ => i += 1,
                }
            }

            let (rel_path, lock_filename) = normalize_file_path(target_file, repo_root);
            let lock_path = locks_dir.join(&lock_filename);

            if !allow_multiple && agent_id != "default-agent" && agent_id != "system" {
                if let Ok(entries) = fs::read_dir(&locks_dir) {
                    for entry in entries.flatten() {
                        let p = entry.path();
                        if p.extension().and_then(|e| e.to_str()) == Some("lock") {
                            if let Some(m) = read_lock_file(&p) {
                                if m.agent_id == agent_id
                                    && m.lock_file != lock_filename
                                    && !is_lock_stale(&p, Some(&m), timeout)
                                {
                                    println!(
                                        "[ERRO] Violação da Regra de Lock Único: Agente '{}' já mantém lock ativo em '{}'. Libere o lock anterior antes de adquirir um novo.",
                                        agent_id, m.file_path
                                    );
                                    return 1;
                                }
                            }
                        }
                    }
                }
            }

            let now = now_epoch_secs();
            let now_iso = epoch_to_iso8601(now);
            let meta = LockMetadata {
                file_path: rel_path.clone(),
                lock_file: lock_filename.clone(),
                agent_id: agent_id.clone(),
                task_id,
                acquired_at: now_iso.clone(),
                last_heartbeat: now_iso,
                timeout_seconds: timeout,
                acquired_epoch: now,
            };

            match OpenOptions::new().write(true).create_new(true).open(&lock_path) {
                Ok(mut f) => {
                    let _ = f.write_all(serialize_lock_metadata(&meta).as_bytes());
                    println!(
                        "[OK] Lock adquirido com sucesso para '{}' por '{}'.",
                        rel_path, agent_id
                    );
                    0
                }
                Err(_) => {
                    let existing = read_lock_file(&lock_path);
                    if !is_lock_stale(&lock_path, existing.as_ref(), timeout) {
                        if let Some(ex) = existing {
                            if ex.agent_id == agent_id {
                                if let Ok(mut f) = File::create(&lock_path) {
                                    let _ = f.write_all(serialize_lock_metadata(&meta).as_bytes());
                                }
                                println!(
                                    "[OK] Lock renovado com sucesso para '{}' pelo agente '{}'.",
                                    rel_path, agent_id
                                );
                                return 0;
                            }
                            println!(
                                "[ERRO] Arquivo bloqueado: lock ativo detido por '{}' desde {}.",
                                ex.agent_id, ex.acquired_at
                            );
                            return 1;
                        }
                    }
                    // Stale override
                    if let Ok(mut f) = File::create(&lock_path) {
                        let _ = f.write_all(serialize_lock_metadata(&meta).as_bytes());
                        println!(
                            "[OK] Lock adquirido com sucesso para '{}' por '{}'.",
                            rel_path, agent_id
                        );
                        return 0;
                    }
                    1
                }
            }
        }
        "release" => {
            if args.len() < 2 {
                eprintln!("[ERRO] Informe o arquivo: sf lock release <file> [--agent <id>]");
                return 1;
            }
            let target_file = &args[1];
            let mut agent_id: Option<String> = None;
            let mut force = false;
            let mut i = 2;
            while i < args.len() {
                match args[i].as_str() {
                    "--agent" if i + 1 < args.len() => {
                        agent_id = Some(args[i + 1].clone());
                        i += 2;
                    }
                    "--force" => {
                        force = true;
                        i += 1;
                    }
                    _ => i += 1,
                }
            }

            let (rel_path, lock_filename) = normalize_file_path(target_file, repo_root);
            let lock_path = locks_dir.join(&lock_filename);
            if !lock_path.exists() {
                println!("[OK] Nenhum lock encontrado para '{}'.", rel_path);
                return 0;
            }
            if !force {
                if let (Some(req_agent), Some(existing)) = (&agent_id, read_lock_file(&lock_path)) {
                    if &existing.agent_id != req_agent {
                        println!(
                            "[ERRO] Permissão negada: lock detido por '{}', e não por '{}'. Use --force para sobrescrever.",
                            existing.agent_id, req_agent
                        );
                        return 1;
                    }
                }
            }
            let _ = fs::remove_file(&lock_path);
            println!("[OK] Lock liberado com sucesso para '{}'.", rel_path);
            0
        }
        "check" => {
            if args.len() < 2 {
                eprintln!("[ERRO] Informe o arquivo: sf lock check <file>");
                return 1;
            }
            let (rel_path, lock_filename) = normalize_file_path(&args[1], repo_root);
            let lock_path = locks_dir.join(&lock_filename);
            if !lock_path.exists() {
                println!(
                    "[LIVRE] O arquivo '{}' não possui lock ativo. Pronto para edição.",
                    rel_path
                );
                return 0;
            }
            let existing = read_lock_file(&lock_path);
            if is_lock_stale(&lock_path, existing.as_ref(), DEFAULT_TIMEOUT_SECONDS) {
                println!(
                    "[EXPIRADO] Lock TRAVADO/STALE encontrado em {}. Pronto para assunção (override).",
                    lock_filename
                );
                2
            } else {
                let holder = existing
                    .map(|m| m.agent_id)
                    .unwrap_or_else(|| "desconhecido".to_string());
                println!(
                    "[BLOQUEADO] Lock ATIVO detido por '{}' em {}.",
                    holder, lock_filename
                );
                1
            }
        }
        "list" => {
            let mut count = 0;
            if let Ok(entries) = fs::read_dir(&locks_dir) {
                for entry in entries.flatten() {
                    let p = entry.path();
                    if p.extension().and_then(|e| e.to_str()) == Some("lock") {
                        if let Some(m) = read_lock_file(&p) {
                            if count == 0 {
                                println!(
                                    "{:<8} {:<20} {:<40} {}",
                                    "STATUS", "AGENTE", "ARQUIVO", "LOCK"
                                );
                                println!("{}", "-".repeat(90));
                            }
                            let st = if is_lock_stale(&p, Some(&m), DEFAULT_TIMEOUT_SECONDS) {
                                "STALE"
                            } else {
                                "ACTIVE"
                            };
                            println!(
                                "{:<8} {:<20} {:<40} {}",
                                st, m.agent_id, m.file_path, m.lock_file
                            );
                            count += 1;
                        }
                    }
                }
            }
            if count == 0 {
                println!("Nenhum lock ativo ou expirado no momento.");
            }
            0
        }
        "clean" => {
            let mut cleaned = 0;
            if let Ok(entries) = fs::read_dir(&locks_dir) {
                for entry in entries.flatten() {
                    let p = entry.path();
                    if p.extension().and_then(|e| e.to_str()) == Some("lock") {
                        let m = read_lock_file(&p);
                        if is_lock_stale(&p, m.as_ref(), DEFAULT_TIMEOUT_SECONDS) {
                            let _ = fs::remove_file(&p);
                            cleaned += 1;
                        }
                    }
                }
            }
            println!("[OK] {} locks expirados foram limpos.", cleaned);
            0
        }
        "release-all" => {
            let mut agent_id = String::new();
            let mut i = 1;
            while i < args.len() {
                if args[i] == "--agent" && i + 1 < args.len() {
                    agent_id = args[i + 1].clone();
                    break;
                }
                i += 1;
            }
            let mut released = 0;
            if let Ok(entries) = fs::read_dir(&locks_dir) {
                for entry in entries.flatten() {
                    let p = entry.path();
                    if p.extension().and_then(|e| e.to_str()) == Some("lock") {
                        if let Some(m) = read_lock_file(&p) {
                            if m.agent_id == agent_id {
                                let _ = fs::remove_file(&p);
                                released += 1;
                            }
                        }
                    }
                }
            }
            println!(
                "[OK] {} locks liberados para o agente '{}'.",
                released, agent_id
            );
            0
        }
        _ => {
            eprintln!("Subcomando desconhecido: {}", sub);
            1
        }
    }
}

fn collect_files_recursive(dir: &Path, ext: &str, out: &mut Vec<PathBuf>) {
    if let Ok(entries) = fs::read_dir(dir) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_dir() {
                let name = p.file_name().unwrap_or_default().to_string_lossy();
                if name != "node_modules" && name != "dist" && name != ".git" && name != "target" {
                    collect_files_recursive(&p, ext, out);
                }
            } else if p.extension().and_then(|e| e.to_str()) == Some(ext) {
                out.push(p);
            }
        }
    }
}

fn has_forbidden_compact_size_override(line: &str) -> bool {
    let is_target_tag = line.contains("<ColumnSelector")
        || (line.contains("<ActionMenu")
            && !line.contains("<ActionMenuItem")
            && !line.contains("<ActionMenuSeparator")
            && !line.contains("<ActionMenuDivider"));
    if !is_target_tag {
        return false;
    }
    const FORBIDDEN_TOKENS: [&str; 6] = ["h-8", "w-8", "h-9", "w-9", "h-10", "w-10"];
    line.split(|c: char| {
        c.is_whitespace() || matches!(c, '"' | '\'' | '`' | '{' | '}' | '(' | ')' | ',')
    })
    .any(|tok| FORBIDDEN_TOKENS.contains(&tok))
}

fn cmd_audit_design(repo_root: &Path) -> i32 {
    let t0 = Instant::now();
    let mut violations: Vec<String> = Vec::new();

    // 1. Verifica existência do DESIGN.md na raiz
    let design_md = repo_root.join("DESIGN.md");
    if !design_md.exists() {
        violations.push("Arquivo obrigatório '/DESIGN.md' ausente na raiz do repositório.".to_string());
    }

    // 1.1 Regra Pétrea DESIGN.md: Proibição absoluta de Badges em Sidebars, Sub-Sidebars, Menus/Selects e PageHeaders
    let badge_free_files = [
        "apps/web/src/features/dashboard/DashboardLayout.tsx",
        "apps/web/src/components/ui/secondary-sidebar.tsx",
        "apps/web/src/components/ui/searchable-select.tsx",
        "apps/web/src/components/ui/page-header.tsx",
        "apps/web/src/features/registry.tsx",
    ];
    for rel_file in &badge_free_files {
        let full_path = repo_root.join(rel_file);
        if let Ok(content) = fs::read_to_string(&full_path) {
            for (line_idx, line) in content.lines().enumerate() {
                let trimmed = line.trim();
                if !trimmed.starts_with("//")
                    && !trimmed.starts_with('*')
                    && (trimmed.contains("<Badge")
                        || trimmed.contains("<StatusBadge")
                        || trimmed.contains("badge?:")
                        || trimmed.contains(".badge"))
                {
                    violations.push(format!(
                        "{}:{}: Uso proibido de Badge em Sidebar/Menu/Select/Header (Regra Pétrea DESIGN.md: zero badges em menus/cabeçalhos).",
                        rel_file,
                        line_idx + 1
                    ));
                }
            }
        }
    }

    // 1.2 Regra Tipográfica DESIGN.md: Sidebar Principal em 14px (text-sm, ícone 18px) e Sub-Sidebar em 13px (text-[13px], ícone 15px)
    if let Ok(dash_content) =
        fs::read_to_string(repo_root.join("apps/web/src/features/dashboard/DashboardLayout.tsx"))
    {
        if !dash_content.contains("rounded-md text-sm") {
            violations.push(
                "apps/web/src/features/dashboard/DashboardLayout.tsx: Sidebar Principal deve usar 'text-sm' (14px) nos itens de navegação conforme DESIGN.md Seção 2.1."
                    .to_string(),
            );
        }
        if dash_content.contains("max-w-6xl") || !dash_content.contains("w-full max-w-none") {
            violations.push(
                "apps/web/src/features/dashboard/DashboardLayout.tsx: Container da ZONA 4 (<main>) deve usar 'w-full max-w-none' (100% horizontal com 'px-6') sem 'max-w-6xl', conforme DESIGN.md Seção 5.1."
                    .to_string(),
            );
        }
    }
    if let Ok(storage_content) =
        fs::read_to_string(repo_root.join("apps/web/src/features/storage/StorageView.tsx"))
    {
        if storage_content.contains("max-w-6xl mx-auto")
            || !storage_content.contains("w-full max-w-none")
        {
            violations.push(
                "apps/web/src/features/storage/StorageView.tsx: Container de conteúdo (<main>) deve usar 'w-full max-w-none' (100% horizontal com 'px-6') sem 'max-w-6xl mx-auto', conforme DESIGN.md Seção 5.1."
                    .to_string(),
            );
        }
    }
    if let Ok(sub_content) =
        fs::read_to_string(repo_root.join("apps/web/src/components/ui/secondary-sidebar.tsx"))
    {
        if !sub_content.contains("text-[13px]") {
            violations.push(
                "apps/web/src/components/ui/secondary-sidebar.tsx: Sub-Sidebar deve usar 'text-[13px]' (13px) nos itens de navegação conforme DESIGN.md Seção 2.1."
                    .to_string(),
            );
        }
        if sub_content.contains("IconLayoutSidebarLeftCollapse") {
            violations.push(
                "apps/web/src/components/ui/secondary-sidebar.tsx: Sub-Sidebar não deve ter botão de recolher nem cabeçalho redundante conforme DESIGN.md Seção 5.0."
                    .to_string(),
            );
        }
    }

    // 1.3 Regra Pétrea DESIGN.md Seção 4.2: ActionMenu (Kebab) deve usar createPortal + position fixed para nunca gerar scroll na grid
    if let Ok(kebab_content) =
        fs::read_to_string(repo_root.join("apps/web/src/components/ui/action-menu.tsx"))
    {
        if !kebab_content.contains("createPortal") || !kebab_content.contains("fixed z-") {
            violations.push(
                "apps/web/src/components/ui/action-menu.tsx: ActionMenu (Kebab) deve renderizar via createPortal com 'fixed' e auto-flip conforme DESIGN.md Seção 4.2 para nunca gerar scroll na tabela."
                    .to_string(),
            );
        }
        if !kebab_content.contains("h-7 w-7") || !kebab_content.contains("shrink-0") {
            violations.push(
                "apps/web/src/components/ui/action-menu.tsx: ActionMenu (Kebab) deve manter botão gatilho 28x28px ('h-7 w-7') com 'shrink-0' conforme DESIGN.md Seção 4.2."
                    .to_string(),
            );
        }
    }

    // 1.4 Regra Pétrea DESIGN.md Seção 5.2: PageHeader subtitle sempre em 1 linha (truncate) e sem ícone duplicado (icon?:)
    if let Ok(header_content) =
        fs::read_to_string(repo_root.join("apps/web/src/components/ui/page-header.tsx"))
    {
        if !header_content.contains("text-muted-foreground truncate") {
            violations.push(
                "apps/web/src/components/ui/page-header.tsx: O 'subtitle' do PageHeader deve conter 'truncate' para garantir exibição sempre em 1 linha conforme DESIGN.md Seção 5.2."
                    .to_string(),
            );
        }
        if header_content.contains("{icon && <span") {
            violations.push(
                "apps/web/src/components/ui/page-header.tsx: O PageHeader não deve renderizar ícone ao lado do <h1> (redundante com o ícone da Sidebar Principal) conforme DESIGN.md Seção 5.2."
                    .to_string(),
            );
        }
        if header_content.contains("IconSettings")
            || header_content.contains("<SliceSettingsDrawer")
        {
            violations.push(
                "apps/web/src/components/ui/page-header.tsx: Proibido renderizar botão de engrenagem (IconSettings) ou <SliceSettingsDrawer /> no PageHeader. Use o botão hambúrguer canônico da Barra de Abas (ZONA 2.2) via ShellDrawerProvider."
                    .to_string(),
            );
        }
    }

    // 1.5 Regra Pétrea DESIGN.md Seção 3: Componente canônico <MarkdownRenderer /> obrigatório
    let md_renderer = repo_root.join("apps/web/src/components/ui/markdown-renderer.tsx");
    if !md_renderer.exists() {
        violations.push(
            "apps/web/src/components/ui/markdown-renderer.tsx: Componente canônico <MarkdownRenderer /> ausente (obrigatório conforme DESIGN.md Seção 3)."
                .to_string(),
        );
    }

    // 1.6 Regra Pétrea DESIGN.md Seção 4.1: <Button /> deve injetar data-sf-save-button e atalho global Ctrl + S (triggerGlobalSaveShortcut)
    if let Ok(btn_content) =
        fs::read_to_string(repo_root.join("apps/web/src/components/ui/button.tsx"))
    {
        if !btn_content.contains("data-sf-save-button")
            || !btn_content.contains("triggerGlobalSaveShortcut")
        {
            violations.push(
                "apps/web/src/components/ui/button.tsx: Componente <Button /> deve expor 'data-sf-save-button' e 'triggerGlobalSaveShortcut' (Ctrl + S universal) conforme DESIGN.md Seção 4.1."
                    .to_string(),
            );
        }
    }

    // 1.7 Regra Pétrea DESIGN.md Seção 3: Proibição global de setas de incremento/decremento (spinners) em campos numéricos
    if let Ok(css_content) = fs::read_to_string(repo_root.join("apps/web/src/index.css")) {
        if !css_content.contains("::-webkit-outer-spin-button")
            || !css_content.contains("::-webkit-inner-spin-button")
        {
            violations.push(
                "apps/web/src/index.css: Deve ocultar globalmente '::-webkit-outer-spin-button' e '::-webkit-inner-spin-button' (proibição de setas em campos numéricos conforme DESIGN.md Seção 3)."
                    .to_string(),
            );
        }
    }
    if let Ok(ci_content) =
        fs::read_to_string(repo_root.join("apps/web/src/components/ui/clearable-input.tsx"))
    {
        if !ci_content.contains("sanitizeNumericText")
            || !ci_content.contains("type === \"number\" ? \"text\" : type")
        {
            violations.push(
                "apps/web/src/components/ui/clearable-input.tsx: Deve converter type=\"number\" em entrada de digitação direta sem spinners conforme DESIGN.md Seção 3."
                    .to_string(),
            );
        }
    }

    // 1.8 Regra Pétrea DESIGN.md Seção 6.4: ColumnSelector deve manter botão gatilho 28x28px (h-7 w-7) com shrink-0 alinhado ao ActionMenu
    if let Ok(col_sel_content) =
        fs::read_to_string(repo_root.join("apps/web/src/components/ui/column-selector.tsx"))
    {
        if !col_sel_content.contains("h-7 w-7") || !col_sel_content.contains("shrink-0") {
            violations.push(
                "apps/web/src/components/ui/column-selector.tsx: ColumnSelector deve manter botão gatilho 28x28px ('h-7 w-7') com 'shrink-0' conforme DESIGN.md Seção 6.4."
                    .to_string(),
            );
        }
    }

    // 2. Audita todas as Views e Componentes em apps/web/src/features/
    let features_dir = repo_root.join("apps/web/src/features");
    let registry_content =
        fs::read_to_string(features_dir.join("registry.tsx")).unwrap_or_default();
    let mut tsx_files = Vec::new();
    collect_files_recursive(&features_dir, "tsx", &mut tsx_files);

    let mut registered_views = 0usize;
    for path in &tsx_files {
        let rel = path
            .strip_prefix(repo_root)
            .unwrap_or(path)
            .to_string_lossy()
            .replace('\\', "/");
        let file_name = path.file_name().unwrap_or_default().to_string_lossy();
        let parent_folder = path
            .parent()
            .and_then(|p| p.file_name())
            .map(|n| n.to_string_lossy().to_string())
            .unwrap_or_default();

        if let Ok(content) = fs::read_to_string(path) {
            let is_test_file = rel.contains("/__tests__/") || file_name.ends_with(".test.tsx");
            if !is_test_file {
                for (line_idx, line) in content.lines().enumerate() {
                    let trimmed = line.trim();
                    if !trimmed.starts_with("//") && !trimmed.starts_with('*') {
                        if trimmed.contains("IconDotsVertical") || trimmed.contains("IconDots") {
                            violations.push(format!(
                                "{}:{}: Uso proibido de ícone Kebab manual ('IconDots*') fora de <ActionMenu /> (use o componente canônico conforme DESIGN.md Seção 4.2).",
                                rel,
                                line_idx + 1
                            ));
                        }
                        if has_forbidden_compact_size_override(trimmed) {
                            violations.push(format!(
                                "{}:{}: Override de dimensão proibido em <ColumnSelector /> / <ActionMenu /> ('{}'). Mantenha o tamanho canônico 28x28px (h-7 w-7) conforme DESIGN.md.",
                                rel,
                                line_idx + 1,
                                trimmed
                            ));
                        }
                        if trimmed.contains("<SliceSettingsDrawer") {
                            violations.push(format!(
                                "{}:{}: Uso proibido de <SliceSettingsDrawer /> diretamente em apps/web/src/features/. Registre via useRegisterShellDrawer() para abrir pelo botão hambúrguer canônico da Barra de Abas (ZONA 2.2).",
                                rel,
                                line_idx + 1
                            ));
                        }
                    }
                }
            }

            // Regra DESIGN.md: Proibido usar <input type="date"> nativo nas telas (exceto menções em strings de documentação no DesignSystemView)
            if file_name != "DesignSystemView.tsx" {
                for (line_idx, line) in content.lines().enumerate() {
                    let trimmed = line.trim();
                    if !trimmed.starts_with("//")
                        && !trimmed.starts_with('*')
                        && (trimmed.contains("<input type=\"date\"")
                            || trimmed.contains("<input type='date'")
                            || trimmed.contains("type=\"date\""))
                    {
                        violations.push(format!(
                            "{}:{}: Uso proibido de input type=\"date\" nativo (use <MaskedInput mask=\"date\" /> conforme DESIGN.md)",
                            rel,
                            line_idx + 1
                        ));
                    }

                    // Regra Pétrea DESIGN.md Seção 4.1: Proibido "Salvar Alterações" ou "Salvar <Substantivo>" em rótulos de botão (usar apenas "Salvar")
                    if !trimmed.starts_with("//")
                        && !trimmed.starts_with('*')
                        && !trimmed.contains("title=")
                        && !trimmed.contains("Salvar (Ctrl + S)")
                        && !trimmed.contains("setStatusMessage")
                        && (trimmed.contains("\"Salvar ")
                            || trimmed.contains(">Salvar ")
                            || trimmed.contains("\"Salvando ")
                            || trimmed.contains(">Salvando "))
                    {
                        violations.push(format!(
                            "{}:{}: Rótulo de botão prolixo '{}' detectado. Use apenas 'Salvar' (e 'Salvando...') com atalho universal Ctrl + S conforme DESIGN.md Seção 4.1.",
                            rel,
                            line_idx + 1,
                            trimmed
                        ));
                    }
                }
            }

            // Regra Registry & Tabler PageHeader: Todo *View.tsx deve exportar FEATURE_META (ou constar em DEFAULT_FEATURE_META) e usar <PageHeader /> ou <ListingHeader /> (exceto views de canvas imersivo customShellLayout: true)
            if file_name.ends_with("View.tsx") {
                registered_views += 1;
                let sibling_meta = path
                    .parent()
                    .and_then(|dir| {
                        fs::read_to_string(dir.join("meta.ts"))
                            .or_else(|_| fs::read_to_string(dir.join("meta.tsx")))
                            .ok()
                    })
                    .unwrap_or_default();
                let is_custom_canvas = content.contains("customShellLayout: true")
                    || sibling_meta.contains("customShellLayout: true");
                if !is_custom_canvas && !content.contains("<PageHeader") && !content.contains("<ListingHeader") {
                    violations.push(format!(
                        "{}: View '{}' não utiliza <PageHeader /> nem <ListingHeader /> (Padrão Tabler obrigatório do DESIGN.md).",
                        rel, parent_folder
                    ));
                }
                if content.contains("pretitle=") {
                    violations.push(format!(
                        "{}: View '{}' utiliza propriedade proibida 'pretitle=' em <PageHeader /> / <ListingHeader /> (removida do DESIGN.md).",
                        rel, parent_folder
                    ));
                }
                for (line_idx, line) in content.lines().enumerate() {
                    if let Some(pos) = line.find("subtitle=\"") {
                        let rest = &line[pos + 10..];
                        if let Some(end_q) = rest.find('"') {
                            let sub_val = &rest[..end_q];
                            let char_len = sub_val.chars().count();
                            if char_len > 65 {
                                violations.push(format!(
                                    "{}:{}: 'subtitle' muito extenso ({} chars > máx 65 chars). Use frase concisa em 1 linha conforme DESIGN.md Seção 5.2.",
                                    rel,
                                    line_idx + 1,
                                    char_len
                                ));
                            }
                        }
                    }
                }
                let in_default_registry =
                    registry_content.contains(&format!("{}: {{", parent_folder));
                let has_local_meta =
                    content.contains("FEATURE_META") || sibling_meta.contains("FEATURE_META");
                let has_slug = content.contains("slug:") || sibling_meta.contains("slug:");
                if !in_default_registry && !has_local_meta {
                    violations.push(format!(
                        "{}: View de fatia vertical '{}' não exporta FEATURE_META nem consta em DEFAULT_FEATURE_META.",
                        rel, parent_folder
                    ));
                } else if has_local_meta && !has_slug && !in_default_registry {
                    violations.push(format!(
                        "{}: FEATURE_META não declara a propriedade obrigatória 'slug:'.",
                        rel
                    ));
                }

                // Regra Pétrea DESIGN.md Seção 6.4: Toda View que renderiza <table deve usar <DataTableCard /> e expor <ColumnSelector /> (ou <ListingFilters />)
                if content.contains("<table") {
                    if !content.contains("<DataTableCard") {
                        violations.push(format!(
                            "{}: View '{}' renderiza <table sem encapsular em <DataTableCard /> (Regra Pétrea DESIGN.md Seção 6).",
                            rel, parent_folder
                        ));
                    }
                    if !content.contains("<ColumnSelector")
                        && !content.contains("<ListingFilters")
                        && !content.contains("<PeriodListingFilters")
                    {
                        violations.push(format!(
                            "{}: View '{}' possui grade/tabela sem <ColumnSelector />, <ListingFilters /> ou <PeriodListingFilters /> para exibir e ordenar colunas (Regra Pétrea DESIGN.md Seção 6.4).",
                            rel, parent_folder
                        ));
                    }
                }
            }
        }
    }

    // 3. Audita as Vertical Slices do Backend em apps/api/src/slices/
    let slices_dir = repo_root.join("apps/api/src/slices");
    let mut backend_slices = 0usize;
    if let Ok(entries) = fs::read_dir(&slices_dir) {
        for entry in entries.flatten() {
            let p = entry.path();
            if p.is_dir() {
                let name = p.file_name().unwrap_or_default().to_string_lossy();
                if !name.starts_with('_') && !name.starts_with('.') {
                    backend_slices += 1;
                    let has_router = p.join("router.py").exists();
                    let has_schemas = p.join("schemas.py").exists();
                    if !has_router && !has_schemas {
                        violations.push(format!(
                            "apps/api/src/slices/{}: Fatia vertical incompleta (ausência de router.py e schemas.py).",
                            name
                        ));
                    }
                }
            }
        }
    }

    let elapsed_us = t0.elapsed().as_micros();
    if violations.is_empty() {
        println!(
            "[OK] [sf audit-design] {} arquivos TSX ({} Views) e {} fatias de API auditados em {:.2}ms — 100% conformes com DESIGN.md!",
            tsx_files.len(),
            registered_views,
            backend_slices,
            elapsed_us as f64 / 1000.0
        );
        0
    } else {
        println!(
            "[FAIL] [sf audit-design] {} violações detectadas em {:.2}ms:",
            violations.len(),
            elapsed_us as f64 / 1000.0
        );
        for v in &violations {
            println!("  - {}", v);
        }
        1
    }
}

fn cmd_info(repo_root: &Path) -> i32 {
    let so_path = repo_root.join("apps/api/src/core/bin/libsf_accel.so");
    let has_so = so_path.exists();

    println!("============================================================");
    println!("SoftForge Native Rust CLI (sf v{})", VERSION);
    println!("============================================================");
    println!("Repositório Raiz : {}", repo_root.display());
    println!(
        "DESIGN.md        : {}",
        if repo_root.join("DESIGN.md").exists() {
            "Presente"
        } else {
            "Ausente"
        }
    );
    println!(
        "Motor sf_accel   : {}",
        if has_so {
            "Ativo (apps/api/src/core/bin/libsf_accel.so — GIL-free)"
        } else {
            "Pendente (cargo build --release em packages/sf-accel)"
        }
    );
    cmd_audit_design(repo_root)
}

fn cmd_verify(repo_root: &Path) -> i32 {
    println!("============================================================");
    println!("SoftForge Rust CLI (sf verify) — Guardrails Unificados");
    println!("============================================================");

    // Passo 0: Auditoria estática nativa em Rust (< 5ms)
    if cmd_audit_design(repo_root) != 0 {
        return 1;
    }

    // Verifica se o venv local possui pytest; caso contrário, se softforge-sandbox-api estiver ativo, delega ao container
    let local_venv_pytest = repo_root.join("apps/api/.venv/bin/pytest");
    if local_venv_pytest.exists() {
        let status = Command::new("python3")
            .arg(repo_root.join("tools/scripts/verify.py"))
            .current_dir(repo_root)
            .status();
        return status.map(|s| s.code().unwrap_or(1)).unwrap_or(1);
    }

    println!("[*] Executando suite de guardrails via tools/scripts/verify.py...");
    let status = Command::new("python3")
        .arg(repo_root.join("tools/scripts/verify.py"))
        .current_dir(repo_root)
        .status();
    status.map(|s| s.code().unwrap_or(1)).unwrap_or(1)
}

fn print_help() {
    println!(
        "SoftForge Native CLI (sf v{}) — Rust Surgical Tooling\n\
         \n\
         Comandos:\n\
         \x20 sf lock <check|acquire|release|list|clean|release-all> [args]  Gerenciador atômico de locks (< 2ms)\n\
         \x20 sf audit-design                                                Auditoria estática de DESIGN.md & Vertical Slices\n\
         \x20 sf verify                                                      Executa audit-design + pipeline de guardrails\n\
         \x20 sf info                                                        Exibe diagnóstico do repositório e status do sf_accel\n",
        VERSION
    );
}

fn main() {
    let args: Vec<String> = env::args().collect();
    let cwd = env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
    let repo_root = find_repo_root(&cwd);

    if args.len() < 2 {
        print_help();
        process::exit(0);
    }

    let code = match args[1].as_str() {
        "lock" => cmd_lock(&args[2..], &repo_root),
        "audit-design" => cmd_audit_design(&repo_root),
        "verify" => cmd_verify(&repo_root),
        "info" | "status" => cmd_info(&repo_root),
        "--version" | "-V" => {
            println!("sf {}", VERSION);
            0
        }
        "--help" | "-h" | "help" => {
            print_help();
            0
        }
        other => {
            eprintln!("Comando desconhecido: '{}'. Use 'sf --help'.", other);
            1
        }
    };

    process::exit(code);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_normalize_file_path_deterministic() {
        let root = Path::new("/tmp/fake_repo");
        let (norm, lock_name) =
            normalize_file_path("apps/web/src/features/design_system/DesignSystemView.tsx", root);
        assert_eq!(
            norm,
            "apps/web/src/features/design_system/designsystemview.tsx"
        );
        assert_eq!(
            lock_name,
            "apps--web--src--features--design_system--designsystemview.tsx.lock"
        );
    }

    #[test]
    fn test_epoch_to_iso8601_format() {
        let iso = epoch_to_iso8601(1729796400);
        assert!(iso.ends_with("+00:00"));
        assert_eq!(iso.len(), 25);
    }

    #[test]
    fn test_has_forbidden_compact_size_override() {
        assert!(has_forbidden_compact_size_override(
            "<ColumnSelector className=\"h-9 w-9 rounded-lg\" />"
        ));
        assert!(has_forbidden_compact_size_override(
            "<ActionMenu className=\"h-8 w-8\" title=\"Ações\">"
        ));
        assert!(!has_forbidden_compact_size_override(
            "<ColumnSelector tableKey=\"/fin/extrato\" />"
        ));
        assert!(!has_forbidden_compact_size_override(
            "<ActionMenu align=\"left\">"
        ));
        assert!(!has_forbidden_compact_size_override(
            "<ActionMenuItem className=\"h-8\" icon={<IconEdit />} label=\"Editar\" />"
        ));
    }
}
