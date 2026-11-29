package com.buyorwait.security;

import jakarta.servlet.http.HttpSession;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;

final class SessionAdmission {
    private final JdbcTemplate database;
    private final TransactionTemplate transaction;

    SessionAdmission(ObjectProvider<JdbcTemplate> database, ObjectProvider<PlatformTransactionManager> manager) {
        this.database = database.getIfAvailable();
        this.transaction = this.database == null ? null : new TransactionTemplate(manager.getObject());
    }

    void admit(Long userId, HttpSession session) {
        admit(userId, session, null);
    }

    void admit(Long userId, HttpSession session, String digest) {
        if (transaction == null) return;
        transaction.executeWithoutResult(status -> {
            // A row lock serializes concurrent admissions for this account across JVMs.
            database.queryForObject("select id from app_user where id = ? for update", Long.class, userId);
            database.update("insert into session_admission(session_id, user_id) values (?, ?)", session.getId(), userId);
            if (digest != null) {
                database.update("insert into auth_refresh_token(digest, session_id) values (?, ?)", digest, session.getId());
            }
            database.update("""
                    delete from session_admission where user_id = ? and session_id in (
                        select session_id from session_admission where user_id = ?
                        order by admitted_at desc, session_id desc offset 3
                    )
                    """, userId, userId);
        });
    }

    String activeRole(com.buyorwait.user.AppUser user, HttpSession session) {
        if (session == null) return null;
        if (database == null) return user.getRole();
        return database.query("""
                select u.role from session_admission a join app_user u on u.id = a.user_id
                where a.session_id = ? and a.user_id = ? and a.admitted_at > current_timestamp - interval '8 hours'
                """, (row, n) -> row.getString(1), session.getId(), user.getId()).stream().findFirst().orElse(null);
    }

    boolean rotateRefresh(Long userId, HttpSession session, String presented, String next) {
        String id = session.getId();
        return Boolean.TRUE.equals(transaction.execute(status -> {
            // Lock the family before reading token state so rotation and reuse cannot race.
            var owners = database.query("""
                    select user_id from session_admission where session_id = ? and user_id = ?
                        and admitted_at > current_timestamp - interval '8 hours' for update
                    """, (row, n) -> row.getLong(1), id, userId);
            if (owners.isEmpty()) return false;
            var states = database.query("select spent from auth_refresh_token where session_id = ? and digest = ?",
                    (row, n) -> row.getBoolean(1), id, presented);
            if (states.isEmpty()) return false;
            if (states.getFirst()) {
                revoke(session);
                return false;
            }
            database.update("update auth_refresh_token set spent = true where digest = ?", presented);
            database.update("insert into auth_refresh_token(digest, session_id) values (?, ?)", next, id);
            return true;
        }));
    }

    boolean available() { return database != null; }

    void revoke(HttpSession session) {
        if (database != null && session != null)
            database.update("delete from session_admission where session_id = ?", session.getId());
    }
}
