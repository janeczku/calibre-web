const standardSidebar = document.getElementById("scnd-nav");

if (standardSidebar) {
    const desktopNavigation = document.querySelector(".sidebar-column .navigation");
    const mobileSidebarContainer = document.getElementById("mobile-sidebar-nav");
    const mobileSidebarToggleIcon = document.querySelector(".mobile-sidebar-toggle-icon");
    const desktopViewport = window.matchMedia("(min-width: 768px)");

    function setMobileSidebarToggleState(isExpanded) {
        if (!mobileSidebarToggleIcon) {
            return;
        }
        mobileSidebarToggleIcon.classList.toggle("bi-caret-right-fill", !isExpanded);
        mobileSidebarToggleIcon.classList.toggle("bi-caret-down-fill", isExpanded);
    }

    function positionStandardSidebar() {
        standardSidebar.classList.toggle("nav", !desktopViewport.matches);
        standardSidebar.classList.toggle("navbar-nav", !desktopViewport.matches);
        if (desktopViewport.matches) {
            desktopNavigation.append(standardSidebar);
        } else {
            mobileSidebarContainer.append(standardSidebar);
        }
        setMobileSidebarToggleState(mobileSidebarContainer.classList.contains("show"));
    }

    mobileSidebarContainer.addEventListener("show.bs.collapse", () => setMobileSidebarToggleState(true));
    mobileSidebarContainer.addEventListener("hide.bs.collapse", () => setMobileSidebarToggleState(false));
    desktopViewport.addEventListener("change", positionStandardSidebar);
    positionStandardSidebar();
}
