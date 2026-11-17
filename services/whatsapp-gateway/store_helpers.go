package main

import (
	"database/sql"
	"fmt"
	"net/url"
	"os"
	"strings"

	waCompanionReg "go.mau.fi/whatsmeow/proto/waCompanionReg"
	"go.mau.fi/whatsmeow/store"
	"go.mau.fi/whatsmeow/types"
	waLog "go.mau.fi/whatsmeow/util/log"
	"google.golang.org/protobuf/proto"
)

// configureWhatsmeowDeviceProps instrui o aparelho principal (Android/iOS) a enviar
// o histórico completo de conversas individuais e grupos (INITIAL_BOOTSTRAP + RECENT + FULL)
// ao parear via QR Code, além de habilitar solicitações de histórico sob demanda (OnDemand).
func configureWhatsmeowDeviceProps() {
	store.DeviceProps.Os = proto.String("SoftForge")
	store.DeviceProps.PlatformType = waCompanionReg.DeviceProps_DESKTOP.Enum()
	store.DeviceProps.RequireFullSync = proto.Bool(true)
	if store.DeviceProps.HistorySyncConfig == nil {
		store.DeviceProps.HistorySyncConfig = &waCompanionReg.DeviceProps_HistorySyncConfig{}
	}
	store.DeviceProps.HistorySyncConfig.FullSyncDaysLimit = proto.Uint32(3650)
	store.DeviceProps.HistorySyncConfig.FullSyncSizeMbLimit = proto.Uint32(10240)
	store.DeviceProps.HistorySyncConfig.StorageQuotaMb = proto.Uint32(10240)
	store.DeviceProps.HistorySyncConfig.RecentSyncDaysLimit = proto.Uint32(3650)
	store.DeviceProps.HistorySyncConfig.SupportGroupHistory = proto.Bool(true)
	store.DeviceProps.HistorySyncConfig.OnDemandReady = proto.Bool(true)
	store.DeviceProps.HistorySyncConfig.CompleteOnDemandReady = proto.Bool(true)
}

func (s *GatewayServer) isPostgres() bool {
	d := strings.ToLower(strings.TrimSpace(s.config.DBDialect))
	return strings.Contains(d, "postgres") || strings.Contains(d, "pgx")
}

// ensurePostgresSchema garante que o schema `whatsmeow` exista no PostgreSQL e injeta
// `search_path=whatsmeow,public` na URI para isolar as tabelas do whatsmeow das migrações Alembic.
func ensurePostgresSchema(rawURI string, schemaName string) (string, error) {
	if schemaName == "" {
		schemaName = "whatsmeow"
	}

	adminURI := rawURI
	finalURI := rawURI
	if parsed, parseErr := url.Parse(rawURI); parseErr == nil {
		qAdmin := parsed.Query()
		if qAdmin.Get("sslmode") == "" {
			qAdmin.Set("sslmode", "disable")
		}
		parsed.RawQuery = qAdmin.Encode()
		adminURI = parsed.String()

		qFinal := parsed.Query()
		if qFinal.Get("search_path") == "" {
			qFinal.Set("search_path", fmt.Sprintf("%s,public", schemaName))
		}
		parsed.RawQuery = qFinal.Encode()
		finalURI = parsed.String()
	} else if !strings.Contains(rawURI, "search_path") {
		sep := "?"
		if strings.Contains(rawURI, "?") {
			sep = "&"
		}
		finalURI = fmt.Sprintf("%s%ssearch_path=%s,public", rawURI, sep, schemaName)
	}

	adminDB, err := sql.Open("postgres", adminURI)
	if err != nil {
		return finalURI, err
	}
	defer adminDB.Close()

	if _, execErr := adminDB.Exec(fmt.Sprintf("CREATE SCHEMA IF NOT EXISTS %s;", schemaName)); execErr != nil {
		return finalURI, execErr
	}
	return finalURI, nil
}

// migrateSQLiteToPostgresIfNeeded importa automaticamente sessões pré-existentes do SQLite
// (`sessions.db`) para o schema `whatsmeow` do PostgreSQL caso o banco Postgres ainda esteja vazio.
func migrateSQLiteToPostgresIfNeeded(pgDB *sql.DB, sqliteFilePath string, logger waLog.Logger) {
	if pgDB == nil || strings.TrimSpace(sqliteFilePath) == "" {
		return
	}
	cleanPath := strings.TrimPrefix(strings.Split(sqliteFilePath, "?")[0], "file:")
	info, statErr := os.Stat(cleanPath)
	if statErr != nil || info.IsDir() || info.Size() == 0 {
		return
	}

	_, _ = pgDB.Exec(`CREATE TABLE IF NOT EXISTS sqlite_migration_state (id INT PRIMARY KEY, migrated_at TIMESTAMPTZ DEFAULT NOW())`)
	var alreadyMigrated int
	if err := pgDB.QueryRow("SELECT COUNT(*) FROM sqlite_migration_state WHERE id = 1").Scan(&alreadyMigrated); err == nil && alreadyMigrated > 0 {
		return
	}

	var pgDevices int
	if err := pgDB.QueryRow("SELECT COUNT(*) FROM whatsmeow_device").Scan(&pgDevices); err != nil {
		return
	}
	if pgDevices > 0 {
		_, _ = pgDB.Exec(`INSERT INTO sqlite_migration_state (id) VALUES (1) ON CONFLICT DO NOTHING`)
		return
	}

	sqDB, openErr := sql.Open("sqlite", fmt.Sprintf("file:%s?mode=ro", cleanPath))
	if openErr != nil {
		return
	}
	defer sqDB.Close()

	var sqDevices int
	if err := sqDB.QueryRow("SELECT COUNT(*) FROM whatsmeow_device").Scan(&sqDevices); err != nil || sqDevices == 0 {
		return
	}

	logger.Infof("Migrando %d dispositivo(s) pareado(s) do SQLite (%s) para PostgreSQL...", sqDevices, cleanPath)

	tables := []string{
		"whatsmeow_device",
		"whatsmeow_identity_keys",
		"whatsmeow_pre_keys",
		"whatsmeow_sessions",
		"whatsmeow_sender_keys",
		"whatsmeow_app_state_sync_keys",
		"whatsmeow_app_state_version",
		"whatsmeow_app_state_mutation_macs",
		"whatsmeow_contacts",
		"whatsmeow_chat_settings",
		"whatsmeow_message_secrets",
		"whatsmeow_privacy_tokens",
		"whatsmeow_lid_map",
		"whatsmeow_event_buffer",
		"instance_sessions",
	}

	for _, tbl := range tables {
		if err := copyTableRowsSQLiteToPostgres(sqDB, pgDB, tbl); err != nil {
			logger.Warnf("Aviso ao copiar tabela %s do SQLite para Postgres: %v", tbl, err)
		}
	}
	_, _ = pgDB.Exec(`INSERT INTO sqlite_migration_state (id) VALUES (1) ON CONFLICT DO NOTHING`)
	logger.Infof("Migração automática SQLite -> PostgreSQL concluída com sucesso!")
}

func copyTableRowsSQLiteToPostgres(srcDB *sql.DB, dstDB *sql.DB, tableName string) error {
	// Descobre tipos de coluna no destino Postgres para converter booleanos 0/1 do SQLite
	colTypes := make(map[string]string)
	typeRows, tErr := dstDB.Query(`
		SELECT column_name, data_type
		FROM information_schema.columns
		WHERE table_name = $1
	`, tableName)
	if tErr == nil {
		for typeRows.Next() {
			var cName, dType string
			if err := typeRows.Scan(&cName, &dType); err == nil {
				colTypes[strings.ToLower(cName)] = strings.ToLower(dType)
			}
		}
		_ = typeRows.Close()
	}

	rows, err := srcDB.Query(fmt.Sprintf("SELECT * FROM %s", tableName))
	if err != nil {
		return nil // Tabela opcional inexistente no SQLite antigo
	}
	defer rows.Close()

	cols, err := rows.Columns()
	if err != nil || len(cols) == 0 {
		return err
	}

	placeholders := make([]string, len(cols))
	quotedCols := make([]string, len(cols))
	for i, c := range cols {
		placeholders[i] = fmt.Sprintf("$%d", i+1)
		quotedCols[i] = fmt.Sprintf(`"%s"`, c)
	}

	insertSQL := fmt.Sprintf(
		"INSERT INTO %s (%s) VALUES (%s) ON CONFLICT DO NOTHING",
		tableName,
		strings.Join(quotedCols, ", "),
		strings.Join(placeholders, ", "),
	)

	tx, err := dstDB.Begin()
	if err != nil {
		return err
	}
	defer func() { _ = tx.Rollback() }()

	for rows.Next() {
		rawVals := make([]any, len(cols))
		scanPtrs := make([]any, len(cols))
		for i := range rawVals {
			scanPtrs[i] = &rawVals[i]
		}
		if err := rows.Scan(scanPtrs...); err != nil {
			return err
		}
		for i, c := range cols {
			if colTypes[strings.ToLower(c)] == "boolean" && rawVals[i] != nil {
				switch v := rawVals[i].(type) {
				case int64:
					rawVals[i] = (v != 0)
				case int:
					rawVals[i] = (v != 0)
				}
			}
		}
		if _, execErr := tx.Exec(insertSQL, rawVals...); execErr != nil {
			return execErr
		}
	}
	return tx.Commit()
}

func (s *GatewayServer) upsertInstanceSession(instanceID string, jid string) {
	if s.db == nil || instanceID == "" || jid == "" {
		return
	}
	if s.isPostgres() {
		_, _ = s.db.Exec(
			`INSERT INTO instance_sessions (instance_id, jid) VALUES ($1, $2)
			 ON CONFLICT (instance_id) DO UPDATE SET jid = EXCLUDED.jid`,
			instanceID, jid,
		)
		return
	}
	_, _ = s.db.Exec(
		"INSERT OR REPLACE INTO instance_sessions (instance_id, jid) VALUES (?, ?)",
		instanceID, jid,
	)
}

func (s *GatewayServer) deleteInstanceSessionRow(instanceID string) {
	if s.db == nil || instanceID == "" {
		return
	}
	if s.isPostgres() {
		_, _ = s.db.Exec("DELETE FROM instance_sessions WHERE instance_id = $1", instanceID)
		return
	}
	_, _ = s.db.Exec("DELETE FROM instance_sessions WHERE instance_id = ?", instanceID)
}

func (s *GatewayServer) lookupInstanceIDByDeviceJID(fullJID string, userPart string) string {
	if s.db == nil {
		return ""
	}
	var instanceID string
	if s.isPostgres() {
		_ = s.db.QueryRow("SELECT instance_id FROM instance_sessions WHERE jid = $1", fullJID).Scan(&instanceID)
		if instanceID == "" && userPart != "" {
			_ = s.db.QueryRow("SELECT instance_id FROM instance_sessions WHERE jid LIKE $1 LIMIT 1", "%"+userPart+"%").Scan(&instanceID)
		}
		return instanceID
	}
	_ = s.db.QueryRow("SELECT instance_id FROM instance_sessions WHERE jid = ?", fullJID).Scan(&instanceID)
	if instanceID == "" && userPart != "" {
		_ = s.db.QueryRow("SELECT instance_id FROM instance_sessions WHERE jid LIKE ? LIMIT 1", "%"+userPart+"%").Scan(&instanceID)
	}
	return instanceID
}

func (s *GatewayServer) lookupSavedJIDByInstanceID(instanceID string) string {
	if s.db == nil || instanceID == "" {
		return ""
	}
	var savedJID string
	if s.isPostgres() {
		_ = s.db.QueryRow("SELECT jid FROM instance_sessions WHERE instance_id = $1", instanceID).Scan(&savedJID)
		return savedJID
	}
	_ = s.db.QueryRow("SELECT jid FROM instance_sessions WHERE instance_id = ?", instanceID).Scan(&savedJID)
	return savedJID
}

func (s *GatewayServer) listSavedInstanceSessions() map[string]string {
	out := make(map[string]string)
	if s.db == nil {
		return out
	}
	rows, err := s.db.Query("SELECT instance_id, jid FROM instance_sessions")
	if err != nil {
		return out
	}
	defer rows.Close()
	for rows.Next() {
		var instID, jid string
		if scanErr := rows.Scan(&instID, &jid); scanErr == nil && instID != "" {
			out[instID] = jid
		}
	}
	return out
}

func (s *GatewayServer) lookupPNFromLID(lidUser string) string {
	if s.db == nil || lidUser == "" {
		return ""
	}
	var pn string
	if s.isPostgres() {
		_ = s.db.QueryRow("SELECT pn FROM whatsmeow_lid_map WHERE lid = $1", lidUser).Scan(&pn)
		return pn
	}
	_ = s.db.QueryRow("SELECT pn FROM whatsmeow_lid_map WHERE lid = ?", lidUser).Scan(&pn)
	return pn
}

func (s *GatewayServer) querySyncedContacts(ourJID string) []map[string]any {
	var contactsPayload []map[string]any
	if s.db == nil || ourJID == "" {
		return contactsPayload
	}

	var query string
	if s.isPostgres() {
		query = `
			SELECT their_jid, COALESCE(full_name, ''), COALESCE(first_name, ''), COALESCE(push_name, ''), COALESCE(business_name, '')
			FROM whatsmeow_contacts
			WHERE our_jid = $1
			  AND (COALESCE(full_name, '') != '' OR COALESCE(first_name, '') != '' OR COALESCE(push_name, '') != '' OR COALESCE(business_name, '') != '')
			LIMIT 2500
		`
	} else {
		query = `
			SELECT their_jid, COALESCE(full_name, ''), COALESCE(first_name, ''), COALESCE(push_name, ''), COALESCE(business_name, '')
			FROM whatsmeow_contacts
			WHERE our_jid = ?
			  AND (COALESCE(full_name, '') != '' OR COALESCE(first_name, '') != '' OR COALESCE(push_name, '') != '' OR COALESCE(business_name, '') != '')
			LIMIT 2500
		`
	}

	rows, qErr := s.db.Query(query, ourJID)
	if qErr != nil {
		return contactsPayload
	}
	defer rows.Close()

	type rawContact struct {
		theirJID  string
		fullName  string
		firstName string
		pushName  string
		bizName   string
	}
	var rawList []rawContact
	for rows.Next() {
		var rc rawContact
		if err := rows.Scan(&rc.theirJID, &rc.fullName, &rc.firstName, &rc.pushName, &rc.bizName); err == nil {
			rawList = append(rawList, rc)
		}
	}

	for _, rc := range rawList {
		parsedJID, pErr := types.ParseJID(rc.theirJID)
		if pErr != nil || parsedJID.Server == types.GroupServer || parsedJID.Server == types.BroadcastServer {
			continue
		}
		phone := s.resolvePhoneFromJID(parsedJID)
		if phone == "" {
			continue
		}
		bestName := ""
		for _, cand := range []string{rc.fullName, rc.firstName, rc.bizName, rc.pushName} {
			if trimmed := strings.TrimSpace(cand); trimmed != "" {
				bestName = trimmed
				break
			}
		}
		if bestName == "" {
			continue
		}
		contactsPayload = append(contactsPayload, map[string]any{
			"phone":        phone,
			"jid":          parsedJID.String(),
			"contact_name": bestName,
		})
	}
	return contactsPayload
}

func (s *GatewayServer) lookupContactBestName(ourJID string, peerJID types.JID) string {
	if s.db == nil || ourJID == "" {
		return ""
	}
	var fullName, firstName, pushName, bizName string
	var err error
	if s.isPostgres() {
		err = s.db.QueryRow(`
			SELECT COALESCE(full_name, ''), COALESCE(first_name, ''), COALESCE(push_name, ''), COALESCE(business_name, '')
			FROM whatsmeow_contacts
			WHERE our_jid = $1 AND (their_jid = $2 OR their_jid LIKE $3)
			LIMIT 1
		`, ourJID, peerJID.String(), peerJID.User+"@%").Scan(&fullName, &firstName, &pushName, &bizName)
	} else {
		err = s.db.QueryRow(`
			SELECT COALESCE(full_name, ''), COALESCE(first_name, ''), COALESCE(push_name, ''), COALESCE(business_name, '')
			FROM whatsmeow_contacts
			WHERE our_jid = ? AND (their_jid = ? OR their_jid LIKE ?)
			LIMIT 1
		`, ourJID, peerJID.String(), peerJID.User+"@%").Scan(&fullName, &firstName, &pushName, &bizName)
	}
	if err != nil {
		return ""
	}
	for _, candidate := range []string{fullName, firstName, bizName, pushName} {
		if c := strings.TrimSpace(candidate); c != "" {
			return c
		}
	}
	return ""
}
