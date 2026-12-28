/* This file is part of the Calibre-Web (https://github.com/janeczku/calibre-web)
 *    Copyright (C) 2020 OzzieIsaacs
 *
 *  This program is free software: you can redistribute it and/or modify
 *  it under the terms of the GNU General Public License as published by
 *  the Free Software Foundation, either version 3 of the License, or
 *  (at your option) any later version.
 *
 *  This program is distributed in the hope that it will be useful,
 *  but WITHOUT ANY WARRANTY; without even the implied warranty of
 *  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 *  GNU General Public License for more details.
 *
 *  You should have received a copy of the GNU General Public License
 *  along with this program. If not, see <http://www.gnu.org/licenses/>.
 */

/* exported TableActions, RestrictionActions, EbookActions, TaskActions, responseHandler */
/* global getPath, confirmDialog */

var selections = [];
var reload = false;
var ratingEditableFields = [];

function syncTomSelects() {
    if (typeof TomSelect === "undefined") {
        return;
    }
    $("select.multi_selector").each(function () {
        if (!this.tomselect) {
            new TomSelect(this, {
                persist: false,
                maxItems: null,
                plugins: ['remove_button'],
                closeAfterSelect: false,
                create: false
            });
        } else {
            this.tomselect.sync();
        }
    });
}

function clearTomSelects() {
    if (typeof TomSelect === "undefined") {
        return;
    }
    $("select.multi_selector").each(function () {
        if (this.tomselect) {
            this.tomselect.clear();
        }
    });
}

$(function() {
    $('#tasktable').bootstrapTable({
        striped: true
    });
    if ($('#tasktable').length) {
        setInterval(function () {
            $.ajax({
                method: "get",
                url: getPath() + "/ajax/emailstat",
                async: true,
                timeout: 900,
                success: function (data) {
                    $('#tasktable').bootstrapTable("load", data);
                }
            });
        }, 1000);
    }

    $("#cancel_task_confirm").click(function() {
        //get data-id attribute of the clicked element
        var taskId = $(this).data("task-id");
        $.ajax({
            method: "post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/canceltask",
            data: JSON.stringify({"task_id": taskId}),
        });
    });
    //triggered when modal is about to be shown
    $("#cancelTaskModal").on("show.bs.modal", function(e) {
        //get data-id attribute of the clicked element and store in button
        var taskId = $(e.relatedTarget).data("task-id");
        $(e.currentTarget).find("#cancel_task_confirm").data("task-id", taskId);
    });

    $("#books-table").on("check.bs.table check-all.bs.table uncheck.bs.table uncheck-all.bs.table",
        function (e, rowsAfter, __) {
            var rows = rowsAfter;

            if (e.type === "uncheck-all") {
                selections = [];
            } else {
                var ids = $.map(!$.isArray(rows) ? [rows] : rows, function (row) {
                    return row.id;
                });

                var func = $.inArray(e.type, ["check", "check-all"]) > -1 ? "union" : "difference";
                selections = window._[func](selections, ids);
            }
            if (selections.length >= 2) {
                $("#merge_books").removeClass("disabled");
                $("#merge_books").attr("aria-disabled", false);
            } else {
                $("#merge_books").addClass("disabled");
                $("#merge_books").attr("aria-disabled", true);
            }
            if (selections.length >= 1) {
                $("#delete_selected_books").removeClass("disabled");
                $("#delete_selected_books").attr("aria-disabled", false);

                $("#archive_selected_books").removeClass("disabled");
                $("#archive_selected_books").attr("aria-disabled", false);

                $("#unarchive_selected_books").removeClass("disabled");
                $("#unarchive_selected_books").attr("aria-disabled", false);

                $("#read_selected_books").removeClass("disabled");
                $("#read_selected_books").attr("aria-disabled", false);

                $("#unread_selected_books").removeClass("disabled");
                $("#unread_selected_books").attr("aria-disabled", false);

                $("#edit_selected_books").removeClass("disabled");
                $("#edit_selected_books").attr("aria-disabled", false);
            } else {
                $("#delete_selected_books").addClass("disabled");
                $("#delete_selected_books").attr("aria-disabled", true);

                $("#archive_selected_books").addClass("disabled");
                $("#archive_selected_books").attr("aria-disabled", true);

                $("#unarchive_selected_books").addClass("disabled");
                $("#unarchive_selected_books").attr("aria-disabled", true);

                $("#read_selected_books").addClass("disabled");
                $("#read_selected_books").attr("aria-disabled", true);

                $("#unread_selected_books").addClass("disabled");
                $("#unread_selected_books").attr("aria-disabled", true);

                $("#edit_selected_books").addClass("disabled");
                $("#edit_selected_books").attr("aria-disabled", true);
            }
            if (selections.length < 1) {
                // $("#book_delete_selection").addClass("disabled");
                // $("#book_delete_selection").attr("aria-disabled", true);
                $("#table_xchange").addClass("disabled");
                $("#table_xchange").attr("aria-disabled", true);
            } else {
                // $("#book_delete_selection").removeClass("disabled");
                // $("#book_delete_selection").attr("aria-disabled", false);
                $("#table_xchange").removeClass("disabled");
                $("#table_xchange").attr("aria-disabled", false);
            }
            handle_header_buttons();
        });

    // Small block to initialize the state of the author/title sort inputs in metadata form
    {
        let checkA = $('#autoupdate_authorsort').prop('checked');
        $('#author_sort_input').prop('disabled', checkA);
        let checkT = $('#autoupdate_titlesort').prop('checked');
        $('#title_sort_input').prop('disabled', checkT);
    }

    // Disable/enable author and title sort input in respect to auto-update title/author sort being checked on or not
    $("#autoupdate_authorsort").on('change', function(event) {
            let checkA = $('#autoupdate_authorsort').prop('checked');
            $('#author_sort_input').prop('disabled', checkA);
    })

    $("#autoupdate_titlesort").on('change', function(event) {
            let checkT = $('#autoupdate_titlesort').prop('checked');
            $('#title_sort_input').prop('disabled', checkT);
    })
    /////

    $("#book_delete_selection").click(function () {
        $("#books-table").bootstrapTable("uncheckAll");
    });

    $("#merge_confirm").click(function() {
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/mergebooks",
            data: JSON.stringify({"Merge_books":selections}),
            success: function success() {
                $("#books-table").bootstrapTable("refresh");
                $("#books-table").bootstrapTable("uncheckAll");
            }
        });
    });

    $("#merge_books").click(function(event) {
        if ($(this).hasClass("disabled")) {
            event.stopPropagation()
        } else {
            $('#mergeModal').modal("show");
        }
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/simulatemerge",
            data: JSON.stringify({"Merge_books":selections}),
            success: function success(booTitles) {
                $('#merge_from').empty();
                $.each(booTitles.from, function(i, item) {
                    $("<span>- " + item + "</span><p></p>").appendTo("#merge_from");
                });
                $("#merge_to").text("- " + booTitles.to);

            }
        });
    });

    $("#edit_selected_books").click(function(event) {
        if ($(this).hasClass("disabled")) {
            event.stopPropagation()
        } else {
            $('#edit_selected_modal').modal("show");
        }
    });

    $(".remove-metadata").change(function() {
        $("#" + $(this).data("field") + "_input").prop("disabled", this.checked);
        if ($(this).data("field") === "rating") {
            setBulkRatingEditable(!this.checked);
        }
    });

    $("#edit_selected_confirm").click(function(event) {
        let removeFields = $(".remove-metadata:checked").map(function() {
            return $(this).data("field");
        }).get();
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/editselectedbooks",
            data: JSON.stringify({
                "selections": selections,
                "title": $("#title_input").val(),
                "title_sort": $("#title_sort_input").val(),
                "author_sort": $("#author_sort_input").val(),
                "authors": $("#authors_input").val(),
                "categories": removeFields.includes("categories") ? "" : $("#categories_input").val(),
                "series": removeFields.includes("series") ? "" : $("#series_input").val(),
                "languages": removeFields.includes("languages") ? "" : $("#languages_input").val(),
                "publishers": removeFields.includes("publishers") ? "" : $("#publishers_input").val(),
                "rating": $("#rating_input").val(),
                "remove_fields": removeFields,
                "comments": $("#comments_input").val().toString(),
                "checkA": $('#autoupdate_authorsort').prop('checked'),
                "checkT": $('#autoupdate_titlesort').prop('checked')
            }),
            success: function success(data) {
                let result = "";
                $("#books-table").bootstrapTable("refresh");
                $("#books-table").bootstrapTable("uncheckAll");

                $("#title_input").val("");
                $("#title_sort_input").val("");
                $("#author_sort_input").val("");
                $("#authors_input").val("");
                $("#categories_input").val("");
                $("#series_input").val("");
                $("#languages_input").val("");
                $("#publishers_input").val("");
                var ratingInput = $("#rating_input");
                ratingInput.val("");
                if (ratingInput.data("rating")) {
                    ratingInput.data("rating").clear();
                }
                $("#rating_remove").prop("checked", false).trigger("change");
                $("#comments_input").val("");
                $(".remove-metadata").prop("checked", false).trigger("change");

                $("#flash_success").remove();
                $("#flash_danger").remove();

                if (!jQuery.isEmptyObject(data)) {
                    data.forEach(function(item) {
                        if (item.success === true) {
                            result = "success";
                        } else {
                            result = "danger";
                        }
                        $(".navbar").after('<div class="row-fluid text-center">' +
                            '<div id="flash_' + result + '" class="alert alert-' + result + '">' + item.msg + '</div>' +
                            '</div>');
                    });
                }
                $(".table.table-striped").bootstrapTable("refresh");
                // handleListServerResponse(data);
            },
            error: function(data) {
                handleListServerResponse([{type: "danger", message: data.responseText}]);
            }
        });
    });

    $(document).on('click', '#archive_selected_books', function(event) {
        if ($(this).hasClass("disabled")) {
            event.stopPropagation()
        } else {
            $('#archive_selected_modal').modal("show");
        }
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/displayselectedbooks",
            data: JSON.stringify({"selections":selections}),
            success: function success(booTitles) {
                $('#display-archive-selected-books').empty();
                $.each(booTitles.books, function(i, item) {
                    $("<span>- " + item + "</span><p></p>").appendTo("#display-archive-selected-books");
                });

            }
        });
    });

    /*$(document).on('click', '#archive_selected_confirm', function(event) {
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/archiveselectedbooks",
            data: JSON.stringify({"selections":selections, "archive": true}),
            success: function success(booTitles) {
                $("#books-table").bootstrapTable("refresh");
                $("#books-table").bootstrapTable("uncheckAll");
            }
        });
    });

    $(document).on('click', '#unarchive_selected_books', function(event) {
        if ($(this).hasClass("disabled")) {
            event.stopPropagation()
        } else {
            $('#unarchive_selected_modal').modal("show");
        }
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/displayselectedbooks",
            data: JSON.stringify({"selections":selections}),
            success: function success(booTitles) {
                $('#display-unarchive-selected-books').empty();
                $.each(booTitles.books, function(i, item) {
                    $("<span>- " + item + "</span><p></p>").appendTo("#display-unarchive-selected-books");
                });

            }
        });
    });

    $(document).on('click', '#unarchive_selected_confirm', function(event) {
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/archiveselectedbooks",
            data: JSON.stringify({"selections":selections, "archive": false}),
            success: function success(booTitles) {
                $("#books-table").bootstrapTable("refresh");
                $("#books-table").bootstrapTable("uncheckAll");
            }
        });
    });

    $(document).on('click', '#delete_selected_books', function(event) {
        if ($(this).hasClass("disabled")) {
            event.stopPropagation()
        } else {
            $('#delete_selected_modal').modal("show");
        }
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/displayselectedbooks",
            data: JSON.stringify({"selections":selections}),
            success: function success(booTitles) {
                $('#display-delete-selected-books').empty();
                $.each(booTitles.books, function(i, item) {
                    $("<span>- " + item + "</span><p></p>").appendTo("#display-delete-selected-books");
                });

            }
        });
    });

    $(document).on('click', '#delete_selected_confirm', function(event) {
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/deleteselectedbooks",
            data: JSON.stringify({"selections":selections}),
            success: function success(booTitles) {
                $("#books-table").bootstrapTable("refresh");
                $("#books-table").bootstrapTable("uncheckAll");
            }
        });
    });

    $(document).on('click', '#read_selected_books', function(event) {
        if ($(this).hasClass("disabled")) {
            event.stopPropagation()
        } else {
            $('#read_selected_modal').modal("show");
        }
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/displayselectedbooks",
            data: JSON.stringify({"selections":selections}),
            success: function success(booTitles) {
                $('#display-read-selected-books').empty();
                $.each(booTitles.books, function(i, item) {
                    $("<span>- " + item + "</span><p></p>").appendTo("#display-read-selected-books");
                });

            }
        });
    });

    $(document).on('click', '#read_selected_confirm', function(event) {
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/readselectedbooks",
            data: JSON.stringify({"selections":selections, "markAsRead": true}),
            success: function success(booTitles) {
                $("#books-table").bootstrapTable("refresh");
                $("#books-table").bootstrapTable("uncheckAll");
            }
        });
    });

    $(document).on('click', '#unread_selected_books', function(event) {
        if ($(this).hasClass("disabled")) {
            event.stopPropagation()
        } else {
            $('#unread_selected_modal').modal("show");
        }
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/displayselectedbooks",
            data: JSON.stringify({"selections":selections}),
            success: function success(booTitles) {
                $('#display-unread-selected-books').empty();
                $.each(booTitles.books, function(i, item) {
                    $("<span>- " + item + "</span><p></p>").appendTo("#display-unread-selected-books");
                });

            }
        });
    });

    $(document).on('click', '#unread_selected_confirm', function(event) {
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/readselectedbooks",
            data: JSON.stringify({"selections":selections, "markAsRead": false}),
            success: function success(booTitles) {
                $("#books-table").bootstrapTable("refresh");
                $("#books-table").bootstrapTable("uncheckAll");
            }
        });
    });*/

    $("#table_xchange").click(function() {
        $.ajax({
            method:"post",
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            url: getPath() + "/ajax/xchange",
            data: JSON.stringify({"xchange":selections}),
            success: function success() {
                $("#books-table").bootstrapTable("refresh");
                $("#books-table").bootstrapTable("uncheckAll");
            }
        });
    });

    var column = [];
    ratingEditableFields = [];
    $("#books-table > thead > tr > th").each(function() {
        var element = {};
        var isRatingField = $(this).attr("data-rating-editable") === "true";
        if (isRatingField) {
            ratingEditableFields.push($(this).attr("data-field"));
        }
        if ($(this).attr("data-edit")) {
            element = {
                editable: {
                    mode: "inline",
                    emptytext: "<span class='bi bi-plus-lg'></span>",
                    ajaxOptions: {
                        contentType: "application/json; charset=utf-8",
                        dataType: "json",
                    },
                    success: function (response, __) {
                        if (!response.success) return response.msg;
                        return {newValue: response.newValue};
                    },
                    params: function (params) {
                        params.checkA = $('#autoupdate_authorsort').prop('checked');
                        params.checkT = $('#autoupdate_titlesort').prop('checked');
                        params.pk = [params.pk];
                        return JSON.stringify(params);
                    }
                }
            };
            if ($(this).attr("data-editable-type") === "wysihtml5") {
                //if (this.id == "comments") {
                element.editable.display = shorten_html;
            }
            if (isRatingField) {
                element.editable.display = function (value) {
                    $(this).html(ratingFormatter(value));
                };
            }
            var validateText = $(this).attr("data-edit-validate");
            if (validateText) {
                element.editable.validate = function (value) {
                    if ($.trim(value) === "") return validateText;
                };
            }
        } else if (isRatingField) {
            element.formatter = ratingFormatter;
            element.escape = false;
        }
        column.push(element);
    });
    // $.fn.editable.defaults.display = comment_display;

    $("#books-table").bootstrapTable({
        iconsPrefix: "bi",
        icons: {
            search: "bi-search",
            columns: "bi-layout-three-columns"
        },
        sidePagination: "server",
        pageList: "[10, 25, 50, 100]",
        queryParams: queryParams,
        pagination: true,
        paginationLoop: false,
        paginationDetailHAlign: "right",
        paginationHAlign: "left",
        idField: "id",
        uniqueId: "id",
        search: true,
        showColumns: true,
        searchAlign: "left",
        showSearchButton : true,
        searchOnEnterKey: true,
        checkboxHeader: true,
        maintainMetaData: true,
        responseHandler: responseHandler,
        columns: column,
        // eslint-disable-next-line no-unused-vars
        onEditableSave: function (field, row, oldvalue, $el) {
            if (field === "ratings" || field.startsWith("custom_column_")) {
                $("#books-table").bootstrapTable("updateCellByUniqueId", {
                    id: row.id,
                    field: field,
                    value: row[field]
                });
                renderEditableRatingCells();
            }
            if ($.inArray(field, [ "title", "sort" ]) !== -1 && $('#autoupdate_titlesort').prop('checked')
                || $.inArray(field, [ "authors", "author_sort" ]) !== -1 && $('#autoupdate_authorsort').prop('checked')) {
                $.ajax({
                    method:"get",
                    dataType: "json",
                    url: getPath() + "/ajax/sort_value/" + field + "/" + row.id,
                    success: function success(data) {
                        var key = Object.keys(data)[0];
                        $("#books-table").bootstrapTable("updateCellByUniqueId", {
                            id: row.id,
                            field: key,
                            value: data[key]
                        });
                    }
                });
            }
        },
        onPostBody () {
            renderEditableRatingCells();
            // Remove all checkboxes from Headers for showing the texts in the column selector
            $('.columns [data-field]').each(function(){
                var elText = $(this).next().text();
                $(this).next().empty();
                var index = elText.lastIndexOf('\n', elText.length - 2);
                if ( index > -1) {
                    elText = elText.substr(index);
                }
                $(this).next().text(elText);
            });
        },
        onPostHeader() {
            $(".form-check").each(function () {
                var item = $(this).parent();
                var parent = item.parent().parent();
                if (parent.prop('nodeName') === "TH") {
                    item.prependTo(parent);
                }
            });

            if ($(".button_head").length) {
                if (!$._data($(".button_head").get(0), "events")) {
                    $(".button_head").on("click", function () {
                        var result = $('#books-table').bootstrapTable('getSelections').map(a => a.id);
                        confirmDialog(
                            "btndelbook",
                            "GeneralDeleteModal",
                            0,
                            function () {
                                $.ajax({
                                    method: "post",
                                    url: getPath() + "/ajax/deletebook",
                                    contentType: "application/json; charset=utf-8",
                                    dataType: "json",
                                    data: JSON.stringify({"bookid": result}),
                                    success: function (data) {
                                        selections = selections.filter((el) => !result.includes(el));
                                        handleListServerResponse(data);
                                    },
                                    error: function (data) {
                                        handleListServerResponse([{type: "danger", message: data.responseText}])
                                    },
                                });
                            }
                        );
                    });
                }
            }
            if ($(".check_head").length) {
                if (!$._data($(".check_head").get(0), "events")) {
                    $(".check_head").on("change", function () {
                        var val = $(this).data("set");
                        var name = $(this).data("name");
                        var data = $(this).data("val");
                        bookCheckboxHeader(val, name, data);
                    });
                }
            }
        },
        // eslint-disable-next-line no-unused-vars
        onColumnSwitch: function (field, checked) {
            var visible = $("#books-table").bootstrapTable("getVisibleColumns");
            var hidden  = $("#books-table").bootstrapTable("getHiddenColumns");
            var st = "";
            visible.forEach(function(item) {
                st += "\"" + item.field + "\":\"" + "true" + "\",";
            });
            hidden.forEach(function(item) {
                st += "\"" + item.field + "\":\"" + "false" + "\",";
            });
            st = st.slice(0, -1);
            $.ajax({
                method:"post",
                contentType: "application/json; charset=utf-8",
                dataType: "json",
                url: getPath() + "/ajax/table_settings",
                data: "{" + st + "}",
            });
            handle_header_buttons();
        },
        onLoadSuccess: function() {
            $("input:radio.check_head:checked").each(function () {
                $(this).prop('checked', false);
            });
            renderEditableRatingCells();
        }
    });

    $("#domain_allow_submit").click(function(event) {
        event.preventDefault();
        $("#domain_add_allow").ajaxForm();
        $(this).closest("form").submit();
        $.ajax ({
            method:"get",
            url: getPath() + "/ajax/domainlist/1",
            async: true,
            timeout: 900,
            success:function(data) {
                $("#domain-allow-table").bootstrapTable("load", data);
            }
        });
    });

    $("#domain-allow-table").bootstrapTable({
        striped: false
    });
    $("#domain_deny_submit").click(function(event) {
        event.preventDefault();
        $("#domain_add_deny").ajaxForm();
        $(this).closest("form").submit();
        $.ajax ({
            method:"get",
            url: getPath() + "/ajax/domainlist/0",
            async: true,
            timeout: 900,
            success:function(data) {
                $("#domain-deny-table").bootstrapTable("load", data);
            }
        });
    });
    $("#domain-deny-table").bootstrapTable({
        striped: false
    });

    function domainHandle(domainId) {
        $.ajax({
            method:"post",
            url: getPath() + "/ajax/deletedomain",
            data: {"domainid":domainId}
        });
        $.ajax({
            method:"get",
            url: getPath() + "/ajax/domainlist/1",
            async: true,
            timeout: 900,
            success:function(data) {
                $("#domain-allow-table").bootstrapTable("load", data);
            }
        });
        $.ajax({
            method:"get",
            url: getPath() + "/ajax/domainlist/0",
            async: true,
            timeout: 900,
            success:function(data) {
                $("#domain-deny-table").bootstrapTable("load", data);
            }
        });
    }
    $("#domain-allow-table").on("click-cell.bs.table", function (field, value, row, $element) {
        if (value === 2) {
            confirmDialog("btndeletedomain", "GeneralDeleteModal", $element.id, domainHandle);
        }
    });
    $("#domain-deny-table").on("click-cell.bs.table", function (field, value, row, $element) {
        if (value === 2) {
            confirmDialog("btndeletedomain", "GeneralDeleteModal", $element.id, domainHandle);
        }
    });

    function setupRestrictionSelect(type, userId) {
        $.ajax({
            method: "get",
            url: getPath() + "/ajax/restrictionelements/" + type + "/" + userId,
            async: true,
            timeout: 900,
            success: function (data) {
                var select = $("#add_element");
                var options = $.map(data, function (item) {
                    return {value: item.id, text: item.text};
                });

                if (typeof TomSelect !== "undefined") {
                    if (select[0].tomselect) {
                        select[0].tomselect.clear(true);
                        select[0].tomselect.clearOptions();
                        select[0].tomselect.addOptions(options);
                        select[0].tomselect.refreshOptions(false);
                        return;
                    }

                    new TomSelect(select[0], {
                        maxItems: null,
                        persist: false,
                        create: false,
                        plugins: ["remove_button"],
                        closeAfterSelect: false,
                        options: options
                    });
                    return;
                }

                select.empty();
                $.each(data, function (_index, item) {
                    select.append($("<option>").val(item.id).text(item.text));
                });
            }
        });
    }

    $("#restrictModal").on("hidden.bs.modal", function () {
        // Destroy table and remove hooks for buttons
        $("#restrict-elements-table").unbind();
        $("#restrict-elements-table").bootstrapTable("destroy");
        $("[id^=submit_]").unbind();
        $("#h1").addClass("hidden");
        $("#h2").addClass("hidden");
        $("#h3").addClass("hidden");
        $("#h4").addClass("hidden");
        $("#submit_allow").removeClass("hidden");
        $("#submit_restrict").removeClass("hidden");
        if ($("#add_element")[0].tomselect) {
            $("#add_element")[0].tomselect.clear(true);
            $("#add_element")[0].tomselect.clearOptions();
            $("#add_element")[0].tomselect.destroy();
        } else {
            $("#add_element").val([]);
            $("#add_element").empty();
        }
    });

    function startTable(target, userId) {
        var type = 0;
        switch(target) {
            case "get_column_values":
                type = 1;
                $("#h2").removeClass("hidden");
                break;
            case "get_tags":
                type = 0;
                $("#h1").removeClass("hidden");
                break;
            case "get_user_column_values":
                type = 3;
                $("#h4").removeClass("hidden");
                break;
            case "get_user_tags":
                type = 2;
                $("#h3").removeClass("hidden");
                break;
            case "denied_tags":
                type = 2;
                $("#h2").removeClass("hidden");
                $("#submit_allow").addClass("hidden");
                $("#submit_restrict").removeClass("hidden");
                break;
            case "allowed_tags":
                type = 2;
                $("#h2").removeClass("hidden");
                $("#submit_restrict").addClass("hidden");
                $("#submit_allow").removeClass("hidden");
                break;
            case "allowed_column_value":
                type = 3;
                $("#h2").removeClass("hidden");
                $("#submit_restrict").addClass("hidden");
                $("#submit_allow").removeClass("hidden");
                break;
            case "denied_column_value":
                type = 3;
                $("#h2").removeClass("hidden");
                $("#submit_allow").addClass("hidden");
                $("#submit_restrict").removeClass("hidden");
                break;
        }

        $("#restrict-elements-table").bootstrapTable({
            url: getPath() + "/ajax/listrestriction/" + type + "/" + userId,
            rowStyle: function(row) {
                if (row.id.charAt(0) === "a") {
                    return {classes: "bg-primary"};
                } else {
                    return {classes: "bg-dark-danger"};
                }
            },
            onLoadSuccess: function () {
                $(".no-records-found").addClass("hidden");
                $(".fixed-table-loading").addClass("hidden");
            },
            onClickCell: function (field, value, row) {
                if (field === 3) {
                    $.ajax ({
                        type: "Post",
                        data: "id=" + row.id + "&type=" + row.type + "&Element=" + encodeURIComponent(row.Element),
                        url: getPath() + "/ajax/deleterestriction/" + type + "/" + userId,
                        async: true,
                        timeout: 900,
                        success:function() {
                            $.ajax({
                                method:"get",
                                url: getPath() + "/ajax/listrestriction/" + type + "/" + userId,
                                async: true,
                                timeout: 900,
                                success:function(data) {
                                    $("#restrict-elements-table").bootstrapTable("load", data);
                                }
                            });
                        }
                    });
                }
            },
            striped: false
        });
        $("#restrict-elements-table").removeClass("table-hover");
        $("#restrict-elements-table").on("editable-save.bs.table", function (e, field, row) {
            $.ajax({
                url: getPath() + "/ajax/editrestriction/" + type + "/" + userId,
                type: "Post",
                data: row
            });
        });
        setupRestrictionSelect(type, userId);
        $("[id^=submit_]").click(function() {
            var selected = $("#add_element").val() || [];
            if (!selected.length) {
                return;
            }
            $(this)[0].blur();
            $.ajax({
                url: getPath() + "/ajax/addrestriction/" + type + "/" + userId,
                type: "Post",
                data: $.param({"add_element[]": selected}, true) + "&" + $(this)[0].name + "=",
                success: function () {
                    if ($("#add_element")[0].tomselect) {
                        $("#add_element")[0].tomselect.clear();
                    } else {
                        $("#add_element").val([]);
                    }
                    $.ajax ({
                        method:"get",
                        url: getPath() + "/ajax/listrestriction/" + type + "/" + userId,
                        async: true,
                        timeout: 900,
                        success:function(data) {
                            $("#restrict-elements-table").bootstrapTable("load", data);
                        }
                    });
                },
                error: function (xhr) {
                    if (xhr.responseText) {
                        alert(xhr.responseText);
                    }
                }
            });
        });
    }

    $("#restrictModal").on("show.bs.modal", function(e) {
         var target = $(e.relatedTarget).attr('id');
         var dataId;
         $(e.relatedTarget).one('focus', function(){$(this).blur();});
         if ($(e.relatedTarget).hasClass("button_head")) {
             dataId = $('#user-table').bootstrapTable('getSelections').map(a => a.id);
         } else {
             dataId = $(e.relatedTarget).data("id");
         }
         startTable(target, dataId);
    });

    // User table handling
    var user_column = [];
    $("#user-table > thead > tr > th").each(function() {
        var element = {};
        if ($(this).attr("data-edit")) {
            element = {
                editable: {
                    mode: "inline",
                    emptytext: "<span class='bi bi-plus-lg'></span>",
                    error: function(response) {
                        return response.responseText;
                    }
                }
            };
        }
        var validateText = $(this).attr("data-edit-validate");
        if (validateText) {
            element.editable.validate = function (value) {
                if ($.trim(value) === "") return validateText;
            };
        }
        user_column.push(element);
    });

    $("#user-table").bootstrapTable({
        iconsPrefix: "bi",
        icons: {
            search: "bi-search",
            columns: "bi-layout-three-columns"
        },
        sidePagination: "server",
        queryParams: queryParams,
        pagination: true,
        paginationLoop: false,
        paginationDetailHAlign: " hidden",
        paginationHAlign: "left",
        idField: "id",
        uniqueId: "id",
        search: true,
        showColumns: true,
        searchAlign: "left",
        showSearchButton : true,
        searchOnEnterKey: true,
        checkboxHeader: true,
        maintainMetaData: true,
        responseHandler: responseHandler,
        columns: user_column,
        onPostBody () {
            // Remove all checkboxes from Headers for showing the texts in the column selector
            $('.columns [data-field]').each(function(){
                var elText = $(this).next().text();
                $(this).next().empty();
                var index = elText.lastIndexOf('\n', elText.length - 2);
                if ( index > -1) {
                    elText = elText.substr(index);
                }
                $(this).next().text(elText);
            });
        },
        onPostHeader () {
            move_header_elements();
        },
        onLoadSuccess: function () {
            loadSuccess();
        },
        onColumnSwitch: function () {
            var visible = $("#user-table").bootstrapTable("getVisibleColumns");
            var hidden  = $("#user-table").bootstrapTable("getHiddenColumns");
            var st = "";
            visible.forEach(function(item) {
                st += "\"" + item.name + "\":\"" + "true" + "\",";
            });
            hidden.forEach(function(item) {
                st += "\"" + item.name + "\":\"" + "false" + "\",";
            });
            st = st.slice(0, -1);
            $.ajax({
                method:"post",
                contentType: "application/json; charset=utf-8",
                dataType: "json",
                url: getPath() + "/ajax/user_table_settings",
                data: "{" + st + "}",
            });
            handle_header_buttons();
        },
    });

    $("#user-table").on("check.bs.table check-all.bs.table uncheck.bs.table uncheck-all.bs.table",
    function (e, rowsAfter, __) {
        var rows = rowsAfter;

        if (e.type === "uncheck-all") {
            selections = [];
        } else {
	        var ids = $.map(!$.isArray(rows) ? [rows] : rows, function (row) {
	            return row.id;
	        });
	        var func = $.inArray(e.type, ["check", "check-all"]) > -1 ? "union" : "difference";
            selections = window._[func](selections, ids);
        }
        handle_header_buttons();
    });
});

function handle_header_buttons () {
    if (selections.length < 1) {
        $(".mass_selection").addClass("disabled");
        $(".mass_selection").attr("aria-disabled", true);
        $(".check_head").attr("aria-disabled", true);
        $(".check_head").attr("disabled", true);
        $(".check_head").prop('checked', false);
        $(".button_head").attr("aria-disabled", true);
        $(".button_head").addClass("disabled");
        $(".multi_head").attr("aria-disabled", true);
        $(".multi_head").addClass("hidden");
        $("select.multi_selector").attr("aria-disabled", true);
        $("select.multi_selector").attr("disabled", true);
        $(".header_select").attr("disabled", true);
        syncTomSelects();
    } else {
        $(".mass_selection").removeClass("disabled");
        $(".mass_selection").attr("aria-disabled", false);
        $(".check_head").attr("aria-disabled", false);
        $(".check_head").removeAttr("disabled");
        $(".button_head").attr("aria-disabled", false);
        $(".button_head").removeClass("disabled");
        $(".multi_head").attr("aria-disabled", false);
        $(".multi_head").removeClass("hidden");
        $("select.multi_selector").attr("aria-disabled", false);
        $("select.multi_selector").removeAttr("disabled");
        $(".header_select").removeAttr("disabled");
        syncTomSelects();
    }
}

/* Function for deleting domain restrictions */
function TableActions (value, row) {
    return [
        "<a class=\"danger remove\"  data-value=\"" + row.id
        + "\" title=\"Remove\">",
        "<i class=\"bi bi-trash3\"></i>",
        "</a>"
    ].join("");
}

/* Function for deleting domain restrictions */
function RestrictionActions (value, row) {
    return [
        "<div class=\"danger remove\" data-restriction-id=\"" + row.id + "\" title=\"Remove\">",
        "<i class=\"bi bi-trash3\"></i>",
        "</div>"
    ].join("");
}

/* Function for deleting books */
function EbookActions (value, row) {
    return [
        "<div class=\"book-remove\" data-bs-toggle=\"modal\" data-bs-target=\"#deleteModal\" data-ajax=\"1\" data-delete-id=\"" + row.id + "\" title=\"Remove\">",
        "<i class=\"bi bi-trash3\"></i>",
        "</div>"
    ].join("");
}

/* Function for deleting Users */
function UserActions (value, row) {
    return [
        "<div class=\"user-remove\" data-value=\"delete\" onclick=\"deleteUser(this, '" + row.id + "')\" data-pk=\"" + row.id + "\" title=\"Remove\">",
        "<i class=\"bi bi-trash3\"></i>",
        "</div>"
    ].join("");
}

/* Function for cancelling tasks */
function TaskActions (value, row) {
    var cancellableStats = [0, 2];
    if (row.task_id && row.is_cancellable && cancellableStats.includes(row.stat)) {
        return [
            "<div class=\"danger task-cancel\" data-bs-toggle=\"modal\" data-bs-target=\"#cancelTaskModal\" data-task-id=\"" + row.task_id + "\" title=\"Cancel\">",
            "<i class=\"bi bi-x-circle\"></i>",
            "</div>"
        ].join("");
    }
    return '';
}

/* Function for keeping checked rows */
function responseHandler(res) {
    $.each(res.rows, function (i, row) {
        row.state = $.inArray(row.id, selections) !== -1;
    });
    return res;
}

function singleUserFormatter(value, row) {
    return '<a class="btn btn-default" onclick="storeLocation()" href="' + window.location.pathname + '/../../admin/user/' + row.id + '">' + this.buttontext + '</a>'
}

function checkboxFormatter(value, row){
    if (value & this.column)
        return '<input type="checkbox" class="chk" data-pk="' + row.id + '" data-name="' + this.field + '" checked onchange="checkboxChange(this, ' + row.id + ', \'' + this.name + '\', ' + this.column + ')">';
    else
        return '<input type="checkbox" class="chk" data-pk="' + row.id + '" data-name="' + this.field + '" onchange="checkboxChange(this, ' + row.id + ', \'' + this.name + '\', ' + this.column + ')">';
}
function bookCheckboxFormatter(value, row){
    if (value)
        return '<input type="checkbox" class="chk" data-pk="' + row.id + '" data-name="' + this.field + '" checked onchange="BookCheckboxChange(this, ' + row.id + ', \'' + this.name + '\')">';
    else
        return '<input type="checkbox" class="chk" data-pk="' + row.id + '" data-name="' + this.field + '" onchange="BookCheckboxChange(this, ' + row.id + ', \'' + this.name + '\')">';
}


function singlecheckboxFormatter(value, row){
    if (value)
        return '<input type="checkbox" class="chk" data-pk="' + row.id + '" data-name="' + this.field + '" checked onchange="checkboxChange(this, ' + row.id + ', \'' + this.name + '\', 0)">';
    else
        return '<input type="checkbox" class="chk" data-pk="' + row.id + '" data-name="' + this.field + '" onchange="checkboxChange(this, ' + row.id + ', \'' + this.name + '\', 0)">';
}

function ratingFormatter(value, __) {
    var rating = normalizeRatingValue(value);
    if (rating <= 0) {
        return "";
    }
    return renderRatingStars(rating);
}

function normalizeRatingValue(value) {
    var rating = Number(value);
    if (!Number.isFinite(rating)) {
        return 0;
    }
    if (rating > 5) {
        rating = rating / 2;
    }
    if (rating < 0) {
        return 0;
    }
    return Math.min(rating, 5);
}

function renderRatingStars(rating) {
    var fullStars = Math.floor(rating);
    var hasHalf = (rating - fullStars) >= 0.5;
    var emptyStars = 5 - fullStars - (hasHalf ? 1 : 0);
    var stars = '<span class="rating small">';
    for (var i = 0; i < fullStars; i++) {
        stars += '<i class="bi bi-star-fill good"></i>';
    }
    if (hasHalf) {
        stars += '<i class="bi bi-star-half good"></i>';
    }
    for (var j = 0; j < emptyStars; j++) {
        stars += '<i class="bi bi-star"></i>';
    }
    stars += '</span>';
    return stars;
}

function getRatingFieldNames() {
    return ratingEditableFields;
}

function renderEditableRatingCells() {
    var ratingFields = getRatingFieldNames();
    ratingFields.forEach(function (field) {
        $("#books-table a[data-name='" + field + "']").each(function () {
            var rawValue = $(this).attr("data-value");
            if (rawValue === undefined || rawValue === null || rawValue === "") {
                rawValue = $(this).text();
            }
            var rating = normalizeRatingValue(rawValue);
            if (rating <= 0) {
                if ($(this).hasClass("editable-empty")) {
                    $(this).html("<span class='bi bi-plus-lg'></span>");
                }
                $(this).attr("data-value", "");
                return;
            }
            $(this).attr("data-value", rating);
            $(this).html(renderRatingStars(rating));
        });
    });
}

function setBulkRatingEditable(enabled) {
    var ratingInput = $("#rating_input");
    var ratingWidget = ratingInput.prev(".rating-input");

    if (!enabled) {
        ratingInput.val("");
        if (ratingInput.data("rating")) {
            ratingInput.data("rating").clear();
        }
    }

    ratingWidget.css("pointer-events", enabled ? "" : "none");
    ratingWidget.css("opacity", enabled ? "" : "0.5");
}

function seriesIndexFormatter(value, __) {
    if (!value) {
        return value;
    }
    formated_value = Number(value).toFixed(2);
    if (formated_value.endsWith(".00")) {
        formated_value = parseInt(formated_value).toString();
    }
    return formated_value;
}


/* Do some hiding disabling after user list is loaded */
function loadSuccess() {
    var guest = $(".editable[data-name='name'][data-value='Guest']");
    guest.editable("disable");
    $("input:radio.check_head:checked").each(function() {
        $(this).prop('checked', false);
    });
    $(".header_select").each(function() {
        $(this).prop("selectedIndex", 0);
    });
    $(".header_select").each(function() {
        $(this).prop("selectedIndex", 0);
    });
    clearTomSelects();
    syncTomSelects();
    $(".editable[data-name='locale'][data-pk='"+guest.data("pk")+"']").editable("disable");
    $(".editable[data-name='locale'][data-pk='"+guest.data("pk")+"']").hide();
    $("input[data-name='admin_role'][data-pk='"+guest.data("pk")+"']").prop("disabled", true);
    $("input[data-name='passwd_role'][data-pk='"+guest.data("pk")+"']").prop("disabled", true);
    $("input[data-name='edit_shelf_role'][data-pk='"+guest.data("pk")+"']").prop("disabled", true);
    $("input[data-name='sidebar_read_and_unread'][data-pk='"+guest.data("pk")+"']").prop("disabled", true);
    $(".user-remove[data-pk='" + guest.data("pk") + "']").hide();
}

function move_header_elements() {
    $(".header_select").each(function () {
        var item = $(this).parent();
        var parent = item.parent().parent();
        if (parent.prop('nodeName') === "TH") {
            item.prependTo(parent);
        }
    });
    $(".form-check").each(function () {
        var item = $(this).parent();
        var parent = item.parent().parent();
        if (parent.prop('nodeName') === "TH") {
            item.prependTo(parent);
        }
    });
    $(".multi_select").each(function () {
        var item = $(this);
        var parent = item.parent().parent();
        if (parent.prop('nodeName') === "TH") {
            item.prependTo(parent);
            item.addClass("myselect");
        }
    });
    syncTomSelects();
    if ($(".multi_head").length) {
        if (!$._data($(".multi_head").get(0), "events")) {
            // Functions have to be here, otherwise the callbacks are not fired if visible columns are changed
            $(".multi_head").on("click", function () {
                var val = $(this).data("set");
                var field = $(this).data("name");
                var result = $('#user-table').bootstrapTable('getSelections').map(a => a.id);
                var values = $("#" + field).val();
                confirmDialog(
                    "restrictions",
                    "GeneralChangeModal",
                    0,
                    function () {
                        $.ajax({
                            method: "post",
                            url: getPath() + "/ajax/editlistusers/" + field,
                            data: {"pk": result, "value": values, "action": val},
                            success: function (data) {
                                handleListServerResponse(data);
                            },
                            error: function (data) {
                                handleListServerResponse([{type: "danger", message: data.responseText}])
                            },
                        });
                    }
                );
            });
        }
    }
    $("#user_delete_selection").click(function () {
        $("#user-table").bootstrapTable("uncheckAll");
    });
    $("#select_locale").on("change", function () {
        selectHeader(this, "locale");
    });
    $("#select_default_language").on("change", function () {
        selectHeader(this, "default_language");
    });
    if ($(".check_head").length) {
        if (!$._data($(".check_head").get(0), "events")) {
            $(".check_head").on("change", function () {
                var val = $(this).data("set");
                var name = $(this).data("name");
                var data = $(this).data("val");
                checkboxHeader(val, name, data);
            });
        }
    }
    if ($(".button_head").length) {
        if (!$._data($(".button_head").get(0), "events")) {
            $(".button_head").on("click", function () {
                var result = $('#user-table').bootstrapTable('getSelections').map(a => a.id);
                confirmDialog(
                    "btndeluser",
                    "GeneralDeleteModal",
                    0,
                    function () {
                        $.ajax({
                            method: "post",
                            url: getPath() + "/ajax/deleteuser",
                            contentType: "application/json; charset=utf-8",
                            dataType: "json",
                            data: JSON.stringify({"userid": result}),
                            success: function (data) {
                                selections = selections.filter((el) => !result.includes(el));
                                handleListServerResponse(data);
                            },
                            error: function (data) {
                                handleListServerResponse([{type: "danger", message: data.responseText}])
                            },
                        });
                    }
                );
            });
        }
    }
}

function handleListServerResponse (data) {
    $("#flash_success").remove();
    $("#flash_danger").remove();
    if (!jQuery.isEmptyObject(data)) {
        data.forEach(function(item) {
            $(".navbar").after('<div class="row-fluid text-center">' +
                '<div id="flash_' + item.type + '" class="alert alert-' + item.type + '">' + item.message + '</div>' +
                '</div>');
        });
    }
    $(".table.table-striped").bootstrapTable("refresh");
}

function checkboxChange(checkbox, userId, field, field_index) {
    $.ajax({
        method: "post",
        url: getPath() + "/ajax/editlistusers/" + field,
        data: {"pk": userId, "field_index": field_index, "value": checkbox.checked},
        error: function(data) {
            handleListServerResponse([{type:"danger", message:data.responseText}])
        },
        success: handleListServerResponse
    });
}

function BookCheckboxChange(checkbox, bookId, field) {
    var value = checkbox.checked ? "True" : "False";
    var element = checkbox;
    $.ajax({
        method: "post",
        url: getPath() + "/ajax/editbooks/" + field,
        data: JSON.stringify({"pk": [bookId], "value": value}),
        contentType: "application/json; charset=utf-8",
        dataType: "json",
        error: function(data) {
            element.checked = !element.checked;
            handleListServerResponse([{type:"danger", message:data.responseText}])
        },
        success: handleListServerResponse
    });
}

function selectHeader(element, field) {
    if (element.value && element.value.toLowerCase() !== "none") {
        confirmDialog(element.id, "GeneralChangeModal", 0, function () {
            var result = $('#user-table').bootstrapTable('getSelections').map(a => a.id);
            $.ajax({
                method: "post",
                url: getPath() + "/ajax/editlistusers/" + field,
                data: {"pk": result, "value": element.value},
                error: function (data) {
                    handleListServerResponse([{type:"danger", message:data.responseText}])
                },
                success: handleListServerResponse,
            });
        },function() {
            $(element).prop("selectedIndex", 0);
        });
    }
}

function bookCheckboxHeader(CheckboxState, text, field_index) {
    confirmDialog(text, "GeneralChangeModal", 0, function() {
        var result = $('#books-table').bootstrapTable('getSelections').map(a => a.id);
        $.ajax({
            method: "post",
            url: getPath() + "/ajax/editbooks/" + field_index,
            data: JSON.stringify({"pk": result, "field_index": field_index, "value": CheckboxState, multi: "True"}),
            contentType: "application/json; charset=utf-8",
            dataType: "json",
            error: function (data) {
                handleListServerResponse([{type:"danger", message:data.responseText}])
            },
            success: function (data) {
                handleListServerResponse (data, true)
            },
        });
    },function() {
        $("input:radio.check_head:checked").each(function() {
            $(this).prop('checked', false);
        });
    });
}

function checkboxHeader(CheckboxState, field, field_index) {
    confirmDialog(field, "GeneralChangeModal", 0, function() {
        var result = $('#user-table').bootstrapTable('getSelections').map(a => a.id);
        $.ajax({
            method: "post",
            url: getPath() + "/ajax/editlistusers/" + field,
            data: {"pk": result, "field_index": field_index, "value": CheckboxState},
            error: function (data) {
                handleListServerResponse([{type:"danger", message:data.responseText}])
            },
            success: function (data) {
                handleListServerResponse (data, true)
            },
        });
    },function() {
        $("input:radio.check_head:checked").each(function() {
            $(this).prop('checked', false);
        });
    });
}

function deleteUser(a, id){
    confirmDialog(
    "btndeluser",
        "GeneralDeleteModal",
        0,
        function() {
            $.ajax({
                method:"post",
                url: getPath() + "/ajax/deleteuser",
                contentType: "application/json; charset=utf-8",
                dataType: "json",
                data: JSON.stringify({"userid": [id]}),
                success: function (data) {
                    userId = parseInt(id, 10);
                    selections = selections.filter(item => item !== userId);
                    handleListServerResponse(data);
                },
                error: function (data) {
                    handleListServerResponse([{type:"danger", message:data.responseText}])
                },
            });
        }
    );
}

function queryParams(params)
{
    params.state = JSON.stringify(selections);
    return params;
}

function storeLocation() {
    window.sessionStorage.setItem("back", window.location.pathname);
}

/*function user_handle (userId) {
    $.ajax({
        method:"post",
        contentType: "application/json; charset=utf-8",
        dataType: "json",
        data: JSON.stringify({"userid": [userId]}),
        url: getPath() + "/ajax/deleteuser",
    });
    $("#user-table").bootstrapTable("refresh");
}*/

function shorten_html(value, __) {
    if(value) {
        $(this).html("[...]");
    }
}
