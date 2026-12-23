# بک‌لاگ Jira — Marketplace Freelance


## Epicها

| کلید | عنوان |
|---|---|
| E1 | Authentication & User Profiles |
| E2 | Project Management (Client side) |
| E3 | Proposals & Hiring |
| E4 | Admin & Platform |

## Storyها

| # | Epic | Summary | Description | Priority | Status |
|---|---|---|---|---|---|
| S1 | E1 | ثبت‌نام و ورود کاربر | به‌عنوان کاربر می‌خواهم با ایمیل و رمز ثبت‌نام و وارد شوم و نقشم را انتخاب کنم (FR-01, FR-02) | Highest | To Do |
| S2 | E1 | تکمیل پروفایل فریلنسر | بیوگرافی، مهارت‌ها، سوابق کاری و تحصیلات (FR-03) | High | To Do |
| S3 | E1 | مدیریت نمونه‌کارها | افزودن، ویرایش و حذف نمونه‌کار با تصویر و لینک (FR-04) | Medium | To Do |
| S4 | E2 | ثبت پروژه جدید | عنوان، توضیحات، دسته‌بندی، بودجه، مهلت (FR-05) | Highest | To Do |
| S5 | E2 | ویرایش و بستن پروژه | (FR-06) | Medium | To Do |
| S6 | E2 | لیست و جست‌وجوی پروژه‌ها | صفحه‌بندی، فیلتر دسته‌بندی/مهارت/بودجه (FR-07, FR-08) | High | To Do |
| S7 | E3 | ارسال پیشنهاد | فریلنسر مبلغ، زمان و توضیح را ثبت می‌کند (FR-09) | Highest | To Do |
| S8 | E3 | بررسی پیشنهادها توسط کارفرما | مشاهده و مقایسه پیشنهادها (FR-10) | High | To Do |
| S9 | E3 | انتخاب فریلنسر | پذیرش پیشنهاد و تغییر وضعیت پروژه (FR-11) | High | To Do |
| S10 | E4 | پنل مدیریت کاربران و پروژه‌ها | مشاهده، مسدودسازی و حذف (FR-15) | Low | To Do |

## Taskها

| # | Summary | Description | Priority | Status |
|---|---|---|---|---|
| T1 | بررسی سیستم‌های مشابه (Ponisha, Upwork) | تحلیل نقش‌ها، فرایند پروژه/پیشنهاد، پروفایل | High | Done |
| T2 | ساخت Repository و ساختار مستندات | marketplace-freelance، README، .gitignore، docs | High | Done |
| T3 | نصب PostgreSQL و ساخت lab_freelance | نصب، pgAdmin، اجرای یک SELECT ساده | Medium | Done |
| T4 | طراحی دیتابیس (ERD) | جلسه بعد | High | To Do |
| T5 | پیاده‌سازی احراز هویت | رمز Hash شده (NFR-01) | High | To Do |

## نکات برد
- ستون‌ها: To Do, In Progress, Done
- حداقل یک آیتم را In Progress بگذارید (مثلاً S1) تا برد زنده به نظر برسد.

## پروژه‌ی نهایی

فهرست پیشنهادی برای ثبت در Jira. وضعیت واقعی هر مورد در برد Jira نگه داشته می‌شود.

| Epic | Story | نیازمندی | شاخه |
|---|---|---|---|
| E5 استخدام و قرارداد | فهرست کوتاه و گفتگوی پیش از استخدام | FR-17 | `feature/hiring-workflow` |
| E5 | ارسال، پذیرش و رد Offer | FR-18 | `feature/hiring-workflow` |
| E5 | ثبت قرارداد و باز شدن فضای کاری | FR-19 | `feature/hiring-workflow` |
| E6 اعلان و اتوماسیون | اعلان‌های درون سایت | FR-20 | `feature/notifications` |
| E6 | صف ایمیل، یادآوری مهلت و گزارش هفتگی | FR-20، FR-21 | `feature/notifications` |
| E7 مدیریت پلتفرم | آمار، نمودار و مدیریت کاربران | FR-22 | `feature/admin-panel` |
| E7 | دسته‌بندی‌ها، مهارت‌ها و گزارش تخلف | FR-22، FR-23 | `feature/admin-panel` |
| E8 یافتن فریلنسر | جست‌وجو و سابقه‌ی پروژه‌ها در پروفایل | FR-24 | `feature/freelancer-search` |
| E9 دستیار هوشمند | پیش‌نویس پروژه برای کارفرما | FR-25 | `feature/ai-assistant` |
| E9 | پیشنهاد و تحلیل پروژه، نوشتن پیشنهاد | FR-26 | `feature/ai-assistant` |
| E10 استقرار | Docker، Compose و تنظیمات محیط | NFR-09 | `feature/deployment` |
| E10 | CI، Health Check، لاگ و صفحه‌های خطا | NFR-10 | `feature/deployment` |
| E10 | به‌روزرسانی README، نیازمندی‌ها و ERD | — | `feature/deployment` |
| E11 قابلیت‌های تکمیلی | ذخیره‌ی پروژه | FR-27 | `feature/saved-projects` |
| E11 | دعوت از فریلنسر | FR-28 | `feature/freelancer-invitation` |
| E11 | کیف پول و پرداخت امن (Escrow) | FR-29 | `feature/wallet-escrow` |
| E11 | حل اختلاف | FR-30 | `feature/dispute-management` |
| E11 | پرداخت مرحله‌ای (Milestone) | FR-31 | `feature/milestones` |
| E11 | زمان‌بندی مصاحبه | FR-32 | `feature/interview-scheduling` |
| E11 | جست‌وجوی معنایی پروژه‌ها | FR-33 | `feature/semantic-search` |
| E11 | پایش با Prometheus و Grafana و هشدارها | NFR-13 | `feature/monitoring-cd` |
| E11 | Continuous Deployment با برگشت به نسخه‌ی قبلی | NFR-14 | `feature/monitoring-cd` |
