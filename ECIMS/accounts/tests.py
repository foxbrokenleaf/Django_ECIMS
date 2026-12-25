"""accounts 应用测试：创建用户、登录、首次部署与系统更新。"""

import io
import os
import sqlite3
import tarfile
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from .roles import Role, set_role
from .updater import UpdateError, UpdateResult, apply_update

User = get_user_model()

# 满足默认密码校验器（长度 / 常见密码 / 纯数字）的测试密码
PASSWORD = "Eq8#kLm2nPq7"
FORM_DATA = {
    "username": "zhangsan",
    "email": "zhangsan@example.com",
    "account_type": "normal",
    "password1": PASSWORD,
    "password2": PASSWORD,
}


class FirstRunSetupTests(TestCase):
    """首次部署：无用户时自动进入创建管理员页面。"""

    def test_root_redirects_to_setup_when_no_users(self):
        response = self.client.get(reverse("home"))
        self.assertRedirects(response, reverse("accounts:setup"))

    def test_login_redirects_to_setup_when_no_users(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertRedirects(response, reverse("accounts:setup"))

    def test_component_page_redirects_to_setup_when_no_users(self):
        response = self.client.get(reverse("components:component_list"))
        self.assertRedirects(response, reverse("accounts:setup"))

    def test_api_returns_setup_required_when_no_users(self):
        response = self.client.get("/api/v1/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "setup_required")

    def test_setup_page_renders(self):
        response = self.client.get(reverse("accounts:setup"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "首次部署初始化")
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'name="password1"')
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_setup_creates_superuser_and_logs_in(self):
        response = self.client.post(reverse("accounts:setup"), FORM_DATA)

        self.assertRedirects(response, settings.LOGIN_REDIRECT_URL)
        user = User.objects.get(username="zhangsan")
        self.assertTrue(user.is_superuser)
        self.assertTrue(user.is_staff)
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual(self.client.session["_auth_user_id"], str(user.pk))
        self.assertEqual(self.client.get(reverse("components:component_list")).status_code, 200)

    def test_setup_redirects_to_login_when_users_exist(self):
        User.objects.create_user("existing", password=PASSWORD)
        response = self.client.get(reverse("accounts:setup"))
        self.assertRedirects(response, reverse("accounts:login"))

    def test_setup_post_is_ignored_when_users_exist(self):
        User.objects.create_superuser("root", "root@example.com", PASSWORD)
        response = self.client.post(reverse("accounts:setup"), {
            **FORM_DATA, "username": "second-root",
        })
        self.assertRedirects(response, reverse("accounts:login"))
        self.assertFalse(User.objects.filter(username="second-root").exists())

    def test_no_redirect_after_first_user_exists(self):
        User.objects.create_user("existing", password=PASSWORD)
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)


class UserCreateViewTests(TestCase):
    """创建账号：仅运维管理员可操作。"""

    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser("root", "root@example.com", PASSWORD)
        cls.member = User.objects.create_user("member", password=PASSWORD)

    def setUp(self):
        self.client.force_login(self.root)

    def test_anonymous_redirected_to_login(self):
        self.client.logout()
        response = self.client.get(reverse("accounts:user_create"))
        expected = f"{reverse('accounts:login')}?next={reverse('accounts:user_create')}"
        self.assertRedirects(response, expected)

    def test_anonymous_cannot_post(self):
        self.client.logout()
        response = self.client.post(reverse("accounts:user_create"), FORM_DATA)
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])
        self.assertFalse(User.objects.filter(username="zhangsan").exists())

    def test_normal_user_forbidden(self):
        self.client.force_login(self.member)
        response = self.client.get(reverse("accounts:user_create"))
        self.assertEqual(response.status_code, 403)

    def test_normal_user_cannot_post(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse("accounts:user_create"), FORM_DATA)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(User.objects.filter(username="zhangsan").exists())

    def test_superuser_get_renders_form_with_csrf(self):
        response = self.client.get(reverse("accounts:user_create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'name="password1"')
        self.assertContains(response, 'name="password2"')
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_superuser_post_creates_normal_user(self):
        response = self.client.post(reverse("accounts:user_create"), FORM_DATA)

        self.assertRedirects(response, reverse("accounts:dashboard"))
        user = User.objects.get(username="zhangsan")
        self.assertTrue(user.check_password(PASSWORD))
        self.assertEqual(user.email, "zhangsan@example.com")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_password_mismatch_does_not_create_user(self):
        data = {**FORM_DATA, "password2": PASSWORD + "x"}
        response = self.client.post(reverse("accounts:user_create"), data)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "两次输入的密码不一致")
        self.assertFalse(User.objects.filter(username="zhangsan").exists())

    def test_duplicate_username_rejected(self):
        User.objects.create_user("zhangsan", password=PASSWORD)
        response = self.client.post(reverse("accounts:user_create"), FORM_DATA)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "该用户名已被占用")
        self.assertEqual(User.objects.filter(username="zhangsan").count(), 1)

    def test_weak_password_rejected_by_validators(self):
        data = {**FORM_DATA, "password1": "12345678", "password2": "12345678"}
        response = self.client.post(reverse("accounts:user_create"), data)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="zhangsan").exists())


class AccountTypeCreateTests(TestCase):
    """创建账号时可选普通用户 / 仓库管理员 / 运维管理员。"""

    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser("root", "root@example.com", PASSWORD)

    def test_create_warehouse_admin(self):
        self.client.force_login(self.root)
        response = self.client.post(
            reverse("accounts:user_create"),
            {**FORM_DATA, "username": "warehouse1", "account_type": "warehouse"},
        )

        self.assertRedirects(response, reverse("accounts:dashboard"))
        user = User.objects.get(username="warehouse1")
        self.assertEqual(user.profile.role, "warehouse")
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

    def test_create_ops_admin(self):
        self.client.force_login(self.root)
        response = self.client.post(
            reverse("accounts:user_create"),
            {**FORM_DATA, "username": "ops1", "account_type": "ops"},
        )

        self.assertRedirects(response, reverse("accounts:dashboard"))
        user = User.objects.get(username="ops1")
        self.assertEqual(user.profile.role, "ops")
        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)

    def test_warehouse_admin_cannot_create_account(self):
        warehouse = User.objects.create_user("warehouse2", password=PASSWORD)
        warehouse.profile.role = "warehouse"
        warehouse.profile.save(update_fields=["role"])
        self.client.force_login(warehouse)
        response = self.client.get(reverse("accounts:user_create"))
        self.assertEqual(response.status_code, 403)


class LoginViewTests(TestCase):
    """任务二：authenticate() 校验 + login() 写入 Session。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("lisi", password=PASSWORD)

    def test_get_renders_login_form_with_csrf(self):
        response = self.client.get(reverse("accounts:login"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="username"')
        self.assertContains(response, 'name="password"')
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_login_success_writes_session(self):
        response = self.client.post(reverse("accounts:login"), {
            "username": "lisi", "password": PASSWORD,
        })

        self.assertRedirects(response, settings.LOGIN_REDIRECT_URL)
        self.assertIn("_auth_user_id", self.client.session)
        self.assertEqual(self.client.session["_auth_user_id"], str(self.user.pk))

    def test_login_failure_shows_error(self):
        response = self.client.post(
            reverse("accounts:login"),
            {"username": "lisi", "password": "wrong-password"},
            follow=True,
        )

        self.assertContains(response, "用户名或密码错误")
        # messages.error 被映射为 Bootstrap 的 danger 样式
        self.assertContains(response, "alert-danger")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_login_honors_next_parameter(self):
        dashboard_url = reverse("accounts:dashboard")
        response = self.client.post(
            f"{reverse('accounts:login')}?next={dashboard_url}",
            {"username": "lisi", "password": PASSWORD},
        )

        self.assertRedirects(response, dashboard_url)

    def test_external_next_is_ignored(self):
        response = self.client.post(
            f"{reverse('accounts:login')}?next=https://evil.example.com/",
            {"username": "lisi", "password": PASSWORD},
        )

        self.assertRedirects(response, settings.LOGIN_REDIRECT_URL)

    def test_authenticated_user_redirected_to_dashboard(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:login"))
        self.assertRedirects(response, reverse("accounts:dashboard"))


class LogoutViewTests(TestCase):
    """任务二：logout() 清除 Session，且只接受 POST。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("wangwu", password=PASSWORD)

    def setUp(self):
        self.client.force_login(self.user)

    def test_post_logout_clears_session(self):
        response = self.client.post(reverse("accounts:logout"))

        self.assertRedirects(response, reverse("accounts:login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_get_logout_not_allowed(self):
        response = self.client.get(reverse("accounts:logout"))
        self.assertEqual(response.status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)


class SystemUpdateViewTests(TestCase):
    """系统更新页面：仅运维管理员可用。"""

    @classmethod
    def setUpTestData(cls):
        cls.root = User.objects.create_superuser("update-root", "root@example.com", PASSWORD)
        cls.member = User.objects.create_user("update-member", password=PASSWORD)

    def test_requires_login(self):
        response = self.client.get(reverse("accounts:system_update"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_normal_user_forbidden(self):
        self.client.force_login(self.member)
        self.assertEqual(
            self.client.get(reverse("accounts:system_update")).status_code, 403,
        )
        response = self.client.post(
            reverse("accounts:system_update"),
            {"package": SimpleUploadedFile("update.zip", b"data")},
        )
        self.assertEqual(response.status_code, 403)

    def test_warehouse_admin_forbidden(self):
        warehouse = User.objects.create_user("update-warehouse", password=PASSWORD)
        set_role(warehouse, Role.WAREHOUSE)
        self.client.force_login(warehouse)
        self.assertEqual(
            self.client.get(reverse("accounts:system_update")).status_code, 403,
        )

    def test_superuser_page_renders(self):
        self.client.force_login(self.root)
        response = self.client.get(reverse("accounts:system_update"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "更新固件")
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertContains(response, 'name="package"')

    def test_superuser_can_upload_clean_package(self):
        self.client.force_login(self.root)
        upload = SimpleUploadedFile("update.zip", b"PK fake", content_type="application/zip")
        result = UpdateResult(
            backup_dir="/tmp/ecims-backup",
            applied=["ECIMS/a.py"],
            skipped=["ECIMS/db.sqlite3"],
            warnings=["受保护文件已跳过"],
            auto_restart=True,
            check_output="System check identified no issues",
        )
        with patch("accounts.views.apply_update", return_value=result) as mocked:
            response = self.client.post(
                reverse("accounts:system_update"),
                {
                    "package": upload,
                    "install_requirements": "on",
                    "run_migrations": "on",
                    "auto_restart": "on",
                    "confirm": "on",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "更新完成")
        self.assertContains(response, "/tmp/ecims-backup")
        self.assertContains(response, "自动重启")
        self.assertTrue(mocked.called)
        args, kwargs = mocked.call_args
        self.assertEqual(args[0].name.split(".")[-1], "zip")
        self.assertTrue(kwargs["install_requirements"])
        self.assertTrue(kwargs["run_migrations"])
        self.assertTrue(kwargs["auto_restart"])

    def test_update_error_shows_backup_dir(self):
        self.client.force_login(self.root)
        with patch(
            "accounts.views.apply_update",
            side_effect=UpdateError("依赖安装失败", backup_dir="/tmp/ecims-backup"),
        ):
            response = self.client.post(
                reverse("accounts:system_update"),
                {
                    "package": SimpleUploadedFile("update.zip", b"PK fake"),
                    "confirm": "on",
                },
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "更新失败")
        self.assertContains(response, "依赖安装失败")
        self.assertContains(response, "/tmp/ecims-backup")

    def test_confirm_is_required(self):
        self.client.force_login(self.root)
        with patch("accounts.views.apply_update") as mocked:
            response = self.client.post(
                reverse("accounts:system_update"),
                {"package": SimpleUploadedFile("update.zip", b"PK fake")},
            )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(mocked.called)

    def test_invalid_extension_is_rejected(self):
        self.client.force_login(self.root)
        with patch("accounts.views.apply_update") as mocked:
            response = self.client.post(
                reverse("accounts:system_update"),
                {"package": SimpleUploadedFile("update.exe", b"data"), "confirm": "on"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "仅支持")
        self.assertFalse(mocked.called)


class UpdaterTests(SimpleTestCase):
    """更新包解压、数据保护、备份与代码更新。"""

    MANAGE_SCRIPT = (
        "import sys\n"
        "if len(sys.argv) > 1 and sys.argv[1] == 'check':\n"
        "    print('System check identified no issues (0 silenced).')\n"
        "    sys.exit(0)\n"
        "sys.exit(0)\n"
    )

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "project"
        (self.root / "ECIMS" / "ECIMS").mkdir(parents=True)
        (self.root / "ECIMS" / "media").mkdir()
        (self.root / "ECIMS" / "certs").mkdir()
        (self.root / "ECIMS" / "manage.py").write_text(self.MANAGE_SCRIPT, encoding="utf-8")
        (self.root / "ECIMS" / "ECIMS" / "settings.py").write_text("OLD_SETTINGS", encoding="utf-8")
        (self.root / "ECIMS" / "old.py").write_text("old", encoding="utf-8")
        (self.root / "requirements.txt").write_text("dummy\n", encoding="utf-8")
        (self.root / "ECIMS" / "media" / "keep.txt").write_text("keep", encoding="utf-8")
        (self.root / "ECIMS" / "certs" / "cert.pem").write_text("cert", encoding="utf-8")
        (self.root / ".ecims_secret_key").write_text("secret", encoding="utf-8")
        self._create_sqlite()

    def _create_sqlite(self):
        conn = sqlite3.connect(self.root / "ECIMS" / "db.sqlite3")
        try:
            conn.execute("CREATE TABLE demo (id INTEGER)")
            conn.execute("INSERT INTO demo VALUES (1)")
            conn.commit()
        finally:
            conn.close()

    def _package_files(self):
        return {
            "ECIMS/manage.py": self.MANAGE_SCRIPT.encode("utf-8"),
            "ECIMS/ECIMS/settings.py": b"NEW_SETTINGS",
            "ECIMS/old.py": b"new",
            "requirements.txt": b"dummy\n",
            "start.sh": b"#!/bin/sh\necho hi\n",
            "ECIMS/db.sqlite3": b"EVIL DB",
            "ECIMS/media/evil.txt": b"evil media",
            "ECIMS/certs/cert.pem": b"evil cert",
            ".ecims_secret_key": b"evil secret",
        }

    def _make_archive(self, suffix=".zip", prefix="Django_ECIMS"):
        archive = Path(self.temp.name) / f"update{suffix}"
        files = self._package_files()
        if suffix == ".zip":
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as zf:
                for name, content in files.items():
                    zf.writestr(f"{prefix}/{name}", content)
        else:
            with tarfile.open(archive, "w:gz") as tf:
                for name, content in files.items():
                    info = tarfile.TarInfo(f"{prefix}/{name}")
                    info.size = len(content)
                    info.mode = 0o755
                    tf.addfile(info, io.BytesIO(content))
        return archive

    def test_zip_update_copies_code_and_preserves_data(self):
        archive = self._make_archive(".zip")
        original_db = (self.root / "ECIMS" / "db.sqlite3").read_bytes()
        result = apply_update(
            archive,
            project_root=self.root,
            install_requirements=False,
            run_migrations=False,
            auto_restart=False,
        )

        self.assertEqual(
            (self.root / "ECIMS" / "ECIMS" / "settings.py").read_text(encoding="utf-8"),
            "NEW_SETTINGS",
        )
        self.assertEqual(
            (self.root / "ECIMS" / "old.py").read_text(encoding="utf-8"), "new",
        )
        self.assertIn("ECIMS/db.sqlite3", result.skipped)
        self.assertIn("ECIMS/media/evil.txt", result.skipped)
        self.assertIn("ECIMS/certs/cert.pem", result.skipped)
        self.assertIn(".ecims_secret_key", result.skipped)
        self.assertEqual((self.root / "ECIMS" / "db.sqlite3").read_bytes(), original_db)
        self.assertEqual(
            (self.root / "ECIMS" / "media" / "keep.txt").read_text(encoding="utf-8"),
            "keep",
        )
        self.assertFalse((self.root / "ECIMS" / "media" / "evil.txt").exists())
        self.assertEqual(
            (self.root / "ECIMS" / "certs" / "cert.pem").read_text(encoding="utf-8"),
            "cert",
        )
        self.assertEqual(
            (self.root / ".ecims_secret_key").read_text(encoding="utf-8"), "secret",
        )
        self.assertTrue(result.warnings)
        backup = Path(result.backup_dir)
        self.assertTrue((backup / "code.zip").is_file())
        self.assertTrue((backup / "db.sqlite3").is_file())
        with zipfile.ZipFile(backup / "code.zip") as zf:
            self.assertEqual(
                zf.read("ECIMS/ECIMS/settings.py").decode("utf-8"), "OLD_SETTINGS",
            )
        start_sh = self.root / "start.sh"
        self.assertTrue(start_sh.is_file())
        if os.name == "posix":
            self.assertTrue(bool(start_sh.stat().st_mode & 0o111))

    def test_tar_gz_update_copies_code(self):
        archive = self._make_archive(".tar.gz")
        apply_update(
            archive,
            project_root=self.root,
            install_requirements=False,
            run_migrations=False,
            auto_restart=False,
        )
        self.assertEqual(
            (self.root / "ECIMS" / "ECIMS" / "settings.py").read_text(encoding="utf-8"),
            "NEW_SETTINGS",
        )

    def test_rejects_path_traversal(self):
        archive = Path(self.temp.name) / "evil.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("Django_ECIMS/ECIMS/manage.py", self.MANAGE_SCRIPT)
            zf.writestr("Django_ECIMS/ECIMS/ECIMS/settings.py", "x")
            zf.writestr("Django_ECIMS/requirements.txt", "x")
            zf.writestr("../evil.txt", "evil")
        with self.assertRaises(UpdateError):
            apply_update(
                archive,
                project_root=self.root,
                install_requirements=False,
                run_migrations=False,
                auto_restart=False,
            )
        self.assertFalse((self.root.parent / "evil.txt").exists())

    def test_rejects_invalid_package_structure(self):
        archive = Path(self.temp.name) / "invalid.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("hello.txt", "hello")
        with self.assertRaises(UpdateError):
            apply_update(
                archive,
                project_root=self.root,
                install_requirements=False,
                run_migrations=False,
                auto_restart=False,
            )


class LoginRequiredTests(TestCase):
    """任务三：@login_required + LOGIN_URL 的跳转行为。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user("zhaoliu", password=PASSWORD)

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("accounts:dashboard"))
        expected = f"{reverse('accounts:login')}?next={reverse('accounts:dashboard')}"
        self.assertRedirects(response, expected)

    def test_existing_component_views_use_settings_login_url(self):
        response = self.client.get(reverse("components:component_list"))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].startswith(reverse("accounts:login")))
        self.assertIn(reverse("components:component_list"), response["Location"])

    def test_dashboard_renders_for_authenticated_user(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("accounts:dashboard"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "个人中心")
        self.assertContains(response, "zhaoliu")
        # 普通用户看不到运维管理入口
        self.assertNotContains(response, "创建账号")
        self.assertNotContains(response, "更新固件")

    def test_superuser_dashboard_shows_management_entry(self):
        root = User.objects.create_superuser("superroot", "root@example.com", PASSWORD)
        self.client.force_login(root)
        response = self.client.get(reverse("accounts:dashboard"))

        self.assertContains(response, "创建账号")
        self.assertContains(response, "更新固件")
        self.assertContains(response, "最近注册的用户")
        self.assertContains(response, f"共 {User.objects.count()} 个账号")
