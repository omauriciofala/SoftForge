import React, { useEffect, useState } from "react";
import { IconCrown, IconEye, IconShield, IconUser } from "@tabler/icons-react";
import { ActionMenu, ActionMenuItem } from "@/components/ui/action-menu";
import { AXIOS_INSTANCE } from "@/lib/api-client";

export type DevRole = "owner" | "admin" | "member" | "viewer";

interface DevUser {
  role: DevRole;
  name: string;
  description: string;
}

const ROLE_ICONS: Record<DevRole, React.ReactNode> = {
  owner: <IconCrown size={15} />,
  admin: <IconShield size={15} />,
  member: <IconUser size={15} />,
  viewer: <IconEye size={15} />,
};

/** Valor fixado em docker/compose.dev.yml. A API confere a própria flag antes de aceitar a entrada. */
export const isDevStack = (): boolean =>
  import.meta.env.VITE_SOFTFORGE_STACK === "development";

export const DevUserMenu: React.FC<{ onSelect: (role: DevRole) => void }> = ({ onSelect }) => {
  const [users, setUsers] = useState<DevUser[]>([]);

  useEffect(() => {
    let active = true;
    AXIOS_INSTANCE.get<DevUser[]>("/api/v1/auth/dev/users")
      .then((res) => {
        if (active && Array.isArray(res?.data)) setUsers(res.data);
      })
      .catch(() => {
        // Sem a lista, o menu não aparece e o login com senha continua disponível
      });
    return () => {
      active = false;
    };
  }, []);

  if (users.length === 0) return null;

  return (
    <ActionMenu align="right" title="Escolher usuário de teste">
      {users.map((user) => (
        <ActionMenuItem
          key={user.role}
          icon={ROLE_ICONS[user.role]}
          title={user.description}
          onClick={() => onSelect(user.role)}
        >
          Entrar como {user.name}
        </ActionMenuItem>
      ))}
    </ActionMenu>
  );
};
